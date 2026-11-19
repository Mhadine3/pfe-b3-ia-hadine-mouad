"""
Collecte des 5 sources - PFE B3 Data & IA, ECE Lyon (HADINE Mouad)
Système de signaux de trading explicables par IA

Usage :
    python extract.py                          # collecte complète des 5 sources
    python extract.py rest scraping            # seulement certaines sources
    python extract.py --depuis 2024-01-01      # historique de prix plus court
    python extract.py --jours-gdelt 7          # fenêtre GDELT de 7 jours
    python extract.py --apercu                 # affiche 10 lignes par source, sans sauvegarde
Sources : rest, fichier, scraping, db, bigdata

Le script suit l'anatomie en six éléments, repérée par les commentaires
numérotés « 1. » à « 6. » ci-dessous.
"""
# ============================================================================
# 2. INITIALISATION : dépendances, secrets du .env, journal
# ============================================================================
import argparse
import logging
import re
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

from sources import bigdata_gdelt, db_dolthub, fichier_fred_bce, rest_eodhd, scraping_wikipedia
from sources.common import Lot, SourceError, env

load_dotenv()  # clés d'API, projet GCP, seuils : jamais écrits dans le code

RACINE = Path(__file__).resolve().parent
DOSSIER_RAW = RACINE / "data" / "raw"
DOSSIER_LOGS = RACINE / "logs"
FORMAT_HORODATAGE = "%Y%m%dT%H%M%S"  # AAAAMMJJTHHMMSS

log = logging.getLogger("extraction")


class FormatSansSecret(logging.Formatter):
    """Format du journal qui masque les secrets, y compris dans les traces d'erreur."""

    def format(self, record: logging.LogRecord) -> str:
        texte = super().format(record)
        texte = re.sub(r"(api_token=)[^&\s]+", r"\1***", texte)
        for secret in secrets_connus():
            texte = texte.replace(secret, "***")
        return texte


def secrets_connus() -> list[str]:
    """Valeurs du .env à ne jamais écrire dans le journal."""
    secrets = [env("EODHD_API_KEY"), env("DOLTHUB_TOKEN")]
    url_base = env("DATABASE_URL") or ""
    mot_de_passe = re.search(r"://[^:/@]+:([^@]+)@", url_base)
    if mot_de_passe:
        secrets.append(mot_de_passe.group(1))
    # "demo" est le jeton public d'EODHD : rien à cacher, et le masquer abîmerait le texte
    return [s for s in secrets if s and s != "demo" and len(s) >= 4]


def initialiser_journal(run_id: str) -> Path:
    """Journal vers la console et vers logs/extraction_<horodatage>.log."""
    DOSSIER_LOGS.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_LOGS / f"extraction_{run_id}.log"
    formatage = FormatSansSecret("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")

    racine = logging.getLogger()  # racine : capte aussi les messages de urllib3, google...
    for h in list(racine.handlers):
        racine.removeHandler(h)
        h.close()
    for handler in (logging.StreamHandler(sys.stdout), logging.FileHandler(chemin, encoding="utf-8")):
        handler.setFormatter(formatage)
        racine.addHandler(handler)
    racine.setLevel(logging.INFO)
    return chemin


# ============================================================================
# 3. RÈGLES DE TRAITEMENT : une fonction par source
#    Chaque fonction renvoie des lots (dossier, nom du fichier, données).
# ============================================================================
def extraire_rest(args) -> list[Lot]:
    """1. Service web REST : cours EODHD des tickers EODHD_TICKERS."""
    return rest_eodhd.collecter(args.depuis, args.apercu)


def extraire_fichier(args) -> list[Lot]:
    """2. Fichiers : 5 séries FRED et l'inflation BCE, complètes."""
    return fichier_fred_bce.collecter(args.depuis, args.apercu)


def extraire_scraping(args) -> list[Lot]:
    """3. Scraping : compositions S&P 500, CAC 40, Euro Stoxx 50."""
    return scraping_wikipedia.collecter(args.depuis, args.apercu)


def extraire_db(args) -> list[Lot]:
    """4. Base de données : SQL sur DoltHub, symboles DOLTHUB_SYMBOLES."""
    return db_dolthub.collecter(args.depuis, args.apercu)


def extraire_bigdata(args) -> list[Lot]:
    """5. Big data : sentiment GDELT agrégé par jour et pays sur BigQuery."""
    return bigdata_gdelt.collecter(args.jours_gdelt, args.apercu)


SOURCES = {
    "rest": extraire_rest,
    "fichier": extraire_fichier,
    "scraping": extraire_scraping,
    "db": extraire_db,
    "bigdata": extraire_bigdata,
}


# ============================================================================
# 6. SAUVEGARDE : données brutes horodatées, jamais écrasées
# ============================================================================
def sauvegarder_brut(dossier: str, nom: str, df: pd.DataFrame, run_id: str) -> Path:
    """Écrit data/raw/<source>/<AAAAMMJJTHHMMSS>_<nom>.csv en UTF-8.

    Le mode "x" refuse d'ouvrir un fichier qui existe déjà : un fichier brut
    n'est jamais remplacé, chaque exécution crée les siens.
    """
    chemin = DOSSIER_RAW / dossier / f"{run_id}_{nom}.csv"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(chemin, "x", encoding="utf-8", newline="") as f:
            df.to_csv(f, index=False)
    except FileExistsError:
        raise SourceError(f"{relatif(chemin)} existe déjà : fichier brut non écrasé") from None
    return chemin


def relatif(chemin: Path) -> Path:
    """Chemin affiché dans le journal, relatif au projet quand c'est possible."""
    try:
        return chemin.relative_to(RACINE)
    except ValueError:
        return chemin


def afficher_apercu(dossier: str, nom: str, df: pd.DataFrame) -> None:
    """Mode --apercu : 10 lignes par fichier, rien n'est sauvegardé."""
    print(f"\n--- {dossier}/{nom} : {len(df):,} lignes au total, les 10 dernières ---")
    with pd.option_context("display.width", 220, "display.max_columns", 20):
        print(df.tail(10).to_string(index=False))


def lire_arguments(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Collecte des 5 sources du projet de signaux de trading.")
    p.add_argument("sources", nargs="*", metavar="source",
                   help=f"sources à lancer parmi {', '.join(SOURCES)} (défaut : toutes)")
    p.add_argument("--depuis", default="2021-01-01", type=date.fromisoformat,
                   help="début de l'historique de prix, AAAA-MM-JJ (défaut : 2021-01-01)")
    p.add_argument("--jours-gdelt", type=int, default=30,
                   help="fenêtre GDELT en jours (défaut : 30)")
    p.add_argument("--apercu", action="store_true",
                   help="affiche 10 lignes par source, sans sauvegarde dans data/raw")
    args = p.parse_args(argv)
    inconnues = [s for s in args.sources if s not in SOURCES]
    if inconnues:
        p.error(f"source(s) inconnue(s) {inconnues}, choix possibles : {', '.join(SOURCES)}")
    args.depuis = args.depuis.isoformat()
    args.sources = args.sources or list(SOURCES)
    return args


# ============================================================================
# 1. POINT DE LANCEMENT UNIQUE : python extract.py
# ============================================================================
def main(argv: list[str] | None = None) -> int:
    args = lire_arguments(argv)
    run_id = datetime.now().strftime(FORMAT_HORODATAGE)
    chemin_log = initialiser_journal(run_id)
    mode = "aperçu (10 lignes, sans sauvegarde)" if args.apercu else "collecte complète"
    log.info("Début de l'extraction %s : %s, sources %s, depuis %s",
             run_id, mode, ", ".join(args.sources), args.depuis)

    bilan, echecs = {}, []
    for nom in args.sources:
        log.info("---- source %s ----", nom)
        try:
            lots = SOURCES[nom](args)  # 3. traitement
            for dossier, fichier, df in lots:
                if args.apercu:
                    afficher_apercu(dossier, fichier, df)
                else:
                    chemin = sauvegarder_brut(dossier, fichier, df, run_id)  # 6. sauvegarde
                    log.info("%s : %d lignes -> %s", nom, len(df), relatif(chemin))
            bilan[nom] = sum(len(df) for _, _, df in lots)

        # 4. GESTION DES ERREURS : la source est journalisée, les autres continuent
        except SourceError as exc:  # erreur prévue : message clair, sans trace
            log.error("%s : ÉCHEC : %s", nom, exc)
            echecs.append(nom)
        except Exception:  # erreur imprévue : trace complète dans le journal
            log.exception("%s : ÉCHEC imprévu", nom)
            echecs.append(nom)

    # 5. FIN DU TRAITEMENT : bilan journalisé et code de sortie
    log.info("==== Bilan %s ====", run_id)
    for nom in args.sources:
        etat = f"{bilan[nom]:>9,} lignes" if nom in bilan else "    ÉCHEC"
        log.info("  %-9s %s", nom, etat)
    log.info("Fin : %d/%d source(s) OK, %d échec(s)%s. Journal : %s",
             len(bilan), len(args.sources), len(echecs),
             f" ({', '.join(echecs)})" if echecs else "", relatif(chemin_log))
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
