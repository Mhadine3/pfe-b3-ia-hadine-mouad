"""
Agrégation des 5 sources dans PostgreSQL - PFE B3 Data & IA, ECE Lyon (HADINE Mouad)
Système de signaux de trading explicables par IA

Lit les DERNIERS fichiers bruts de data/raw (écrits par extract.py), applique la
chaîne brut -> nettoyé -> homogène -> agrégé -> final, puis importe le résultat
dans la base, sans doublon. Documentation : IMPORT.md et docs/regles_nettoyage.md.

Usage :
    python aggregate.py                          # toutes les étapes
    python aggregate.py univers macro dataset    # seulement certaines étapes
    python aggregate.py --depuis 2024-01-01      # historique plus court
    python aggregate.py --sans-base              # chaîne et fichiers seulement, sans import
Étapes, toujours exécutées dans cet ordre :
    univers (wikipedia), macro (fred, bce), dolthub, eodhd, gdelt, dataset

Variables du .env : DATABASE_URL (obligatoire sauf --sans-base),
RAW_DIR (défaut data/raw), ETAPES_DIR (défaut data/etapes).
Code de sortie : 0 si tout a réussi, 1 si une étape a échoué, 2 si la
configuration empêche de démarrer (base injoignable, DATABASE_URL absente).
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

from aggregation import chargement, etapes

RACINE = Path(__file__).resolve().parent
SCHEMA = RACINE / "db" / "schema.sql"
DOSSIER_LOGS = RACINE / "logs"
FORMAT_HORODATAGE = "%Y%m%dT%H%M%S"

ETAPES = ["univers", "macro", "dolthub", "eodhd", "gdelt", "dataset"]
SOURCES_PAR_ETAPE = {
    "univers": ["wikipedia"],
    "macro": ["fred", "bce"],
    "dolthub": ["dolthub"],
    "eodhd": ["eodhd"],
    "gdelt": ["gdelt"],
    "dataset": [],
}

log = logging.getLogger("agregation")


# =============================================================================
# Initialisation : .env, dossiers, journal
# =============================================================================
def dossier(variable: str, defaut: Path) -> Path:
    """Dossier lu dans le .env ; un chemin relatif part de la racine du projet."""
    valeur = os.getenv(variable)
    if not valeur:
        return defaut
    chemin = Path(valeur)
    return chemin if chemin.is_absolute() else RACINE / chemin


def relatif(chemin: Path) -> str:
    """Chemin relatif au projet (jamais /home/<nom> dans la base ni le journal)."""
    try:
        return str(Path(chemin).resolve().relative_to(RACINE)).replace("\\", "/")
    except ValueError:
        return Path(chemin).name


class FormatSansSecret(logging.Formatter):
    """Masque le mot de passe de DATABASE_URL s'il apparaît dans un message."""

    def format(self, record: logging.LogRecord) -> str:
        return re.sub(r"(postgres(?:ql)?://[^:/@\s]+:)[^@\s]+@", r"\1***@", super().format(record))


def initialiser_journal(run_id: str) -> Path:
    DOSSIER_LOGS.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_LOGS / f"agregation_{run_id}.log"
    formatage = FormatSansSecret("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    racine = logging.getLogger()
    for h in list(racine.handlers):
        racine.removeHandler(h)
        h.close()
    for handler in (logging.StreamHandler(sys.stdout), logging.FileHandler(chemin, encoding="utf-8")):
        handler.setFormatter(formatage)
        racine.addHandler(handler)
    racine.setLevel(logging.INFO)
    return chemin


def lire_arguments(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Agrège les 5 sources et les importe dans PostgreSQL.")
    p.add_argument("etapes", nargs="*", metavar="etape",
                   help=f"étapes parmi {', '.join(ETAPES)} (défaut : toutes)")
    p.add_argument("--depuis", default="2021-01-01", type=date.fromisoformat,
                   help="premier jour gardé, AAAA-MM-JJ (défaut : 2021-01-01)")
    p.add_argument("--sans-base", action="store_true",
                   help="exécute la chaîne et écrit les fichiers d'étapes, sans importer")
    args = p.parse_args(argv)
    inconnues = [e for e in args.etapes if e not in ETAPES]
    if inconnues:
        p.error(f"étape(s) inconnue(s) {inconnues}, choix possibles : {', '.join(ETAPES)}")
    demandees = set(args.etapes or ETAPES)
    if args.sans_base:
        demandees.discard("dataset")  # la table finale est calculée par la base
        if demandees & {"dolthub", "eodhd"}:
            demandees.add("univers")  # sans base, l'univers d'actifs vient du fichier Wikipedia
    args.etapes = [e for e in ETAPES if e in demandees]  # ordre imposé
    return args


def connecter():
    import psycopg

    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL absente du fichier .env (voir .env.example et IMPORT.md)")
    try:
        return psycopg.connect(url)
    except psycopg.OperationalError as exc:
        premiere_ligne = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        raise RuntimeError(f"connexion à la base impossible : {premiere_ligne}") from None


# =============================================================================
# Traitement d'une source : chaîne puis import, tracé dans execution_chargement
# =============================================================================
def importer(conn, sortie: etapes.Sortie) -> chargement.Bilan:
    t = sortie.tables
    if sortie.source == "wikipedia":
        return chargement.charger_univers(conn, t["actif"], t["composition_indice"], sortie.jour_fichier)
    if sortie.source in ("fred", "bce"):
        return chargement.charger_observations(conn, t[f"observation_indicateur_{sortie.source}"])
    if sortie.source in ("eodhd", "dolthub"):
        return chargement.charger_cours(conn, t[f"cours_quotidien_{sortie.source}"], sortie.source)
    return chargement.charger_sentiment(conn, t["sentiment_quotidien"])


def traiter_source(chaine, conn, contexte, etape: str, source: str) -> dict:
    """Chaîne complète d'une source, puis import. Une erreur n'arrête pas les autres sources."""
    log.info("---- %s : source %s ----", etape, source)
    ligne = {"etape": etape, "source": source, "lues": 0, "rejetees": 0, "ecrites": 0,
             "deja": 0, "statut": "ECHEC"}
    id_execution = None
    try:
        try:
            fichiers = etapes.derniers_fichiers(chaine.dossier_raw, source)
            noms = "; ".join(relatif(p) for p in fichiers)
        except etapes.DonneesAbsentes:
            noms = None
        if conn is not None:
            id_execution = chargement.ouvrir_execution(conn, etape, source, noms)

        sortie = etapes.executer_chaine(chaine, source, contexte)
        rejets = chaine.rejets_par_motif(source)
        ligne["lues"] = sortie.lignes_lues

        if conn is None:
            ligne["statut"] = "FICHIERS"
        else:
            bilan = importer(conn, sortie)
            if bilan.non_reliees:
                rejets["ACTIF_INCONNU"] = rejets.get("ACTIF_INCONNU", 0) + bilan.non_reliees
            chargement.terminer_execution(conn, id_execution, "SUCCES", sortie.lignes_lues, bilan,
                                          rejets, bilan.detail)
            ligne.update(ecrites=bilan.ecrites, deja=bilan.deja_presentes, statut="SUCCES")
            log.info("%s : import %s", source, bilan.detail)
            if source == "wikipedia":
                contexte.tickers_connus |= chargement.tickers_connus(conn)
        ligne["rejetees"] = sum(rejets.values())

    except etapes.DonneesAbsentes as exc:  # erreur prévue
        log.error("%s : ÉCHEC : %s", source, exc)
        _echec(conn, id_execution, str(exc))
    except Exception as exc:  # erreur imprévue : trace complète dans le journal
        log.exception("%s : ÉCHEC imprévu", source)
        _echec(conn, id_execution, f"{type(exc).__name__}: {str(exc)[:500]}")
    return ligne


def _echec(conn, id_execution, message: str) -> None:
    if conn is None or id_execution is None:
        return
    try:
        conn.rollback()
        chargement.terminer_execution(conn, id_execution, "ECHEC", message=message)
    except Exception:
        log.exception("impossible d'enregistrer l'échec dans execution_chargement")


def traiter_dataset(chaine, conn) -> dict:
    """Étape dataset : recalcul de la table finale dataset_quotidien et export CSV."""
    log.info("---- dataset : table finale dataset_quotidien ----")
    ligne = {"etape": "dataset", "source": "-", "lues": 0, "rejetees": 0, "ecrites": 0,
             "deja": 0, "statut": "ECHEC"}
    id_execution = None
    try:
        id_execution = chargement.ouvrir_execution(conn, "dataset", None, None)
        export = chaine.dossier / "05_final" / "dataset_quotidien.csv"
        n = chargement.rafraichir_dataset(conn, export)
        bilan = chargement.Bilan(inserees=n, detail=f"{n} lignes (actif x jour) dans dataset_quotidien")
        chargement.terminer_execution(conn, id_execution, "SUCCES", 0, bilan, None, bilan.detail)
        log.info("dataset : %d lignes, export %s", n, relatif(export))
        ligne.update(ecrites=n, statut="SUCCES")
    except Exception as exc:
        log.exception("dataset : ÉCHEC imprévu")
        _echec(conn, id_execution, f"{type(exc).__name__}: {str(exc)[:500]}")
    return ligne


# =============================================================================
# Point de lancement unique : python aggregate.py
# =============================================================================
def main(argv: list[str] | None = None) -> int:
    load_dotenv(RACINE / ".env")
    args = lire_arguments(argv)
    run_id = datetime.now().strftime(FORMAT_HORODATAGE)
    chemin_log = initialiser_journal(run_id)
    dossier_raw = dossier("RAW_DIR", RACINE / "data" / "raw")
    dossier_etapes = dossier("ETAPES_DIR", RACINE / "data" / "etapes")
    log.info("Début de l'agrégation %s : étapes %s, depuis %s, données brutes %s%s",
             run_id, ", ".join(args.etapes), args.depuis, relatif(dossier_raw),
             " (sans base)" if args.sans_base else "")

    conn = None
    if not args.sans_base:
        try:
            conn = connecter()
            chargement.appliquer_schema(conn, SCHEMA)
            log.info("Schéma appliqué : %s", relatif(SCHEMA))
        except Exception as exc:
            log.error("ARRÊT : %s", exc)
            return 2

    chaine = etapes.Chaine(run_id, dossier_raw, dossier_etapes, args.depuis)
    contexte = etapes.Contexte(chargement.tickers_connus(conn) if conn else set())
    resultats = []
    try:
        for etape in args.etapes:
            if etape == "dataset":
                resultats.append(traiter_dataset(chaine, conn))
            for source in SOURCES_PAR_ETAPE[etape]:
                resultats.append(traiter_source(chaine, conn, contexte, etape, source))
    finally:
        chemin_csv, chemin_md = chaine.ecrire_impacts()
        if conn is not None:
            conn.close()

    # Bilan journalisé et code de sortie
    log.info("==== Bilan %s ====", run_id)
    log.info("  %-8s %-10s %8s %9s %8s %9s  %s", "étape", "source", "lues", "rejetées", "écrites",
             "déjà là", "statut")
    for r in resultats:
        log.info("  %-8s %-10s %8d %9d %8d %9d  %s", r["etape"], r["source"], r["lues"], r["rejetees"],
                 r["ecrites"], r["deja"], r["statut"])
    echecs = [f"{r['etape']}/{r['source']}" for r in resultats if r["statut"] == "ECHEC"]
    log.info("Fichiers d'étapes : %s ; impacts : %s", relatif(chaine.dossier), relatif(chemin_md))
    log.info("Fin : %d/%d traitement(s) OK, %d échec(s)%s. Journal : %s",
             len(resultats) - len(echecs), len(resultats), len(echecs),
             f" ({', '.join(echecs)})" if echecs else "", relatif(chemin_log))
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
