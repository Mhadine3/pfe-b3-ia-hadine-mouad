"""Procédures de tri RGPD : applique les durées de conservation du registre.

Voir docs/rgpd.md (registre des traitements et procédures de tri).

Traitements, dans l'ordre :
  T1  data/raw/      fichiers bruts de plus de 90 jours : supprimés (ou archivés en zip,
                     archives elles-mêmes supprimées après 365 jours)
      data/etapes/   fichiers intermédiaires d'agrégation (01_brut ... 05_final, rejets,
                     impacts) : même règle des 90 jours. Un dossier d'exécution
                     data/etapes/<run_id>/ est supprimé en entier quand l'exécution a plus
                     de 90 jours (date lue dans <run_id>). Jamais archivé : il contient des
                     copies des fichiers bruts et se régénère avec aggregate.py.
                     Dossier : ETAPES_DIR du .env s'il est défini, comme pour aggregate.py.
  T2  logs/          journaux d'API (api*.log) de plus de 180 jours : supprimés
  T3  logs/          autres journaux (collecte, agrégation) de plus de 365 jours : supprimés
  T4  base           execution_chargement de plus de 12 mois : supprimées
                     (rejet_chargement suit par ON DELETE CASCADE)
  T5  contrôle       en-têtes des fichiers bruts comparés à la liste des colonnes
                     autorisées : une colonne inattendue (ex. Actor1Name, SOURCEURL)
                     est signalée et le script sort en code 1

Usage :
    python db/purge_rgpd.py --dry-run          # montre ce qui serait fait, ne touche à rien
    python db/purge_rgpd.py                    # applique
    python db/purge_rgpd.py --archiver         # T1 : archive au lieu de supprimer
    python db/purge_rgpd.py --raw-jours 30 --journal-mois 6

Base : connexion par DATABASE_URL (fichier .env). Sans DATABASE_URL, T4 est
ignoré avec un message. Pilote : psycopg (v3) ou psycopg2.

Journal : hors simulation, la sortie est aussi ajoutée à logs/purge_rgpd_AAAA-MM.log.
Un fichier par mois : il cesse d'être modifié à la fin du mois, donc T3 peut le
supprimer après 365 jours (un fichier unique, modifié chaque nuit, ne l'aurait jamais été).

Planification (une fois par jour, 3 h 30) :
  Linux/macOS, crontab -e :
    30 3 * * * cd /chemin/du/projet && .venv/bin/python db/purge_rgpd.py
  Windows, Planificateur de tâches (invite de commandes) :
    schtasks /Create /SC DAILY /ST 03:30 /TN "PFE purge RGPD" ^
      /TR "cmd /c cd /d C:\\chemin\\du\\projet && .venv\\Scripts\\python.exe db\\purge_rgpd.py"
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
RAW = RACINE / "data" / "raw"
ARCHIVE = RACINE / "data" / "archive"
ETAPES_DEFAUT = RACINE / "data" / "etapes"
FORMAT_RUN_ID = "%Y%m%dT%H%M%S"  # nom des dossiers data/etapes/<run_id>/ (aggregate.py)
LOGS = RACINE / "logs"

# T5 : colonnes autorisées par source (format des données brutes, docs/backlog.md).
# FRED et BCE ne sont pas contrôlés : fichiers gardés tels que publiés, au format
# imposé par le fournisseur (séries statistiques nationales, aucune personne).
COLONNES_AUTORISEES = {
    "eodhd": {"ticker", "date", "open", "high", "low", "close", "adjusted_close", "volume"},
    "wikipedia": {"indice", "ticker", "entreprise", "secteur"},
    "dolthub": {"date", "act_symbol", "open", "high", "low", "close", "volume"},
    "gdelt": {"jour", "pays", "nb_evenements", "nb_mentions", "ton_moyen", "goldstein_moyen"},
}


def anciens(dossier: Path, motif: str, jours: int) -> list[Path]:
    """Fichiers du dossier (récursif) dont la dernière modification dépasse `jours`."""
    if not dossier.exists():
        return []
    limite = time.time() - jours * 86400
    return sorted(p for p in dossier.rglob(motif) if p.is_file() and p.stat().st_mtime < limite)


def supprimer(fichiers: list[Path], titre: str, dry_run: bool) -> int:
    print(f"{titre} : {len(fichiers)} fichier(s)")
    for p in fichiers:
        print(f"   {'[à supprimer]' if dry_run else 'supprimé'} {p.relative_to(RACINE)}")
        if not dry_run:
            p.unlink()
    return len(fichiers)


def archiver(fichiers: list[Path], jours: int, dry_run: bool) -> int:
    print(f"T1 data/raw > {jours} jours : {len(fichiers)} fichier(s) à archiver")
    if not fichiers or dry_run:
        for p in fichiers:
            print(f"   [à archiver] {p.relative_to(RACINE)}")
        return len(fichiers)
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    zip_path = ARCHIVE / f"raw_{datetime.now():%Y%m%dT%H%M%S}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in fichiers:
            z.write(p, p.relative_to(RAW))
    for p in fichiers:
        p.unlink()
    print(f"   archivé dans {zip_path.relative_to(RACINE)}")
    return len(fichiers)


def dossier_etapes() -> Path:
    """Dossier des fichiers d'étapes : ETAPES_DIR du .env, sinon data/etapes."""
    valeur = os.getenv("ETAPES_DIR")
    if not valeur:
        return ETAPES_DEFAUT
    chemin = Path(valeur)
    return chemin if chemin.is_absolute() else RACINE / chemin


def date_execution(dossier: Path) -> float:
    """Date d'une exécution : lue dans le nom <run_id>, sinon fichier le plus récent."""
    try:
        return datetime.strptime(dossier.name, FORMAT_RUN_ID).timestamp()
    except ValueError:
        dates = [p.stat().st_mtime for p in dossier.rglob("*") if p.is_file()]
        return max(dates, default=dossier.stat().st_mtime)


def affiche(chemin: Path) -> Path:
    try:
        return chemin.relative_to(RACINE)
    except ValueError:
        return chemin


def purger_etapes(jours: int, dry_run: bool) -> int:
    """T1 data/etapes : supprime les exécutions (et fichiers isolés) de plus de `jours`."""
    etapes = dossier_etapes()
    titre = f"T1 data/etapes > {jours} jours"
    if not etapes.exists():
        print(f"{titre} : 0 exécution(s)")
        return 0
    limite = time.time() - jours * 86400
    runs = sorted(d for d in etapes.iterdir() if d.is_dir() and date_execution(d) < limite)
    isoles = sorted(p for p in etapes.iterdir() if p.is_file() and p.stat().st_mtime < limite)
    print(f"{titre} : {len(runs)} exécution(s), {len(isoles)} fichier(s) isolé(s)")
    for d in runs:
        nb = sum(1 for p in d.rglob("*") if p.is_file())
        print(f"   {'[à supprimer]' if dry_run else 'supprimé'} {affiche(d)}/ ({nb} fichier(s))")
        if not dry_run:
            shutil.rmtree(d)
    for p in isoles:
        print(f"   {'[à supprimer]' if dry_run else 'supprimé'} {affiche(p)}")
        if not dry_run:
            p.unlink()
    return len(runs) + len(isoles)


def purger_journal(mois: int, dry_run: bool) -> None:
    url = os.getenv("DATABASE_URL")
    if not url:
        print("T4 journal des chargements : DATABASE_URL absent, étape ignorée")
        return
    try:
        import psycopg as pg
    except ImportError:
        import psycopg2 as pg  # type: ignore[no-redef]
    condition = "debut < now() - make_interval(months => %s)"
    with pg.connect(url) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM execution_chargement WHERE {condition}", (mois,))
        n = cur.fetchone()[0]
        if dry_run:
            print(f"T4 journal des chargements > {mois} mois : {n} exécution(s) à supprimer")
            return
        cur.execute(f"DELETE FROM execution_chargement WHERE {condition}", (mois,))
        conn.commit()
        print(f"T4 journal des chargements > {mois} mois : {cur.rowcount} exécution(s) supprimée(s)")


def controler_colonnes() -> int:
    """T5 : signale toute colonne non prévue dans les fichiers bruts contrôlés."""
    alertes = 0
    nb = 0
    for source, autorisees in COLONNES_AUTORISEES.items():
        for p in sorted((RAW / source).glob("*.csv")) if (RAW / source).exists() else []:
            nb += 1
            with p.open(encoding="utf-8", newline="") as f:
                entete = next(csv.reader(f), [])
            en_trop = {c.strip() for c in entete} - autorisees
            if en_trop:
                alertes += 1
                print(f"   ALERTE {p.relative_to(RACINE)} : colonnes non prévues {sorted(en_trop)}")
    print(f"T5 contrôle des colonnes : {nb} fichier(s) contrôlé(s), {alertes} alerte(s)")
    return alertes


class SortieDouble:
    """Écrit à la fois à l'écran et dans le journal mensuel de la purge."""

    def __init__(self, ecran, fichier):
        self.ecran, self.fichier = ecran, fichier

    def write(self, texte):
        self.ecran.write(texte)
        self.fichier.write(texte)

    def flush(self):
        self.ecran.flush()
        self.fichier.flush()


def main() -> int:
    ap = argparse.ArgumentParser(description="Applique les durées de conservation RGPD du projet.")
    ap.add_argument("--dry-run", action="store_true", help="affiche sans rien modifier")
    ap.add_argument("--archiver", action="store_true", help="T1 : archive en zip au lieu de supprimer")
    ap.add_argument("--raw-jours", type=int, default=90,
                    help="T1 : durée de conservation de data/raw et data/etapes (défaut : 90)")
    ap.add_argument("--archive-jours", type=int, default=365)
    ap.add_argument("--logs-api-jours", type=int, default=180)
    ap.add_argument("--logs-jours", type=int, default=365)
    ap.add_argument("--journal-mois", type=int, default=12)
    args = ap.parse_args()

    try:
        from dotenv import load_dotenv
        load_dotenv(RACINE / ".env")
    except ImportError:
        pass

    if not args.dry_run:  # la simulation ne touche à rien, pas même au journal
        LOGS.mkdir(parents=True, exist_ok=True)
        journal = open(LOGS / f"purge_rgpd_{datetime.now():%Y-%m}.log", "a", encoding="utf-8")
        sys.stdout = SortieDouble(sys.__stdout__, journal)

    print(f"Purge RGPD du {datetime.now():%Y-%m-%d %H:%M:%S}{' (simulation)' if args.dry_run else ''}")
    raw = anciens(RAW, "*", args.raw_jours)
    if args.archiver:
        archiver(raw, args.raw_jours, args.dry_run)
    else:
        supprimer(raw, f"T1 data/raw > {args.raw_jours} jours", args.dry_run)
    purger_etapes(args.raw_jours, args.dry_run)
    supprimer(anciens(ARCHIVE, "*.zip", args.archive_jours),
              f"T1 archives data/archive > {args.archive_jours} jours", args.dry_run)
    supprimer(anciens(LOGS, "api*.log", args.logs_api_jours),
              f"T2 journaux d'API > {args.logs_api_jours} jours", args.dry_run)
    autres = [p for p in anciens(LOGS, "*.log", args.logs_jours) if not p.name.startswith("api")]
    supprimer(autres, f"T3 autres journaux > {args.logs_jours} jours", args.dry_run)

    code = 0
    try:
        purger_journal(args.journal_mois, args.dry_run)
    except Exception as e:  # la base peut être arrêtée : les autres traitements restent faits
        print(f"T4 ERREUR : {type(e).__name__}: {e}")
        code = 1
    if controler_colonnes():
        code = 1
    print("Terminé" + (" avec alerte(s) ou erreur(s)" if code else ""))
    return code


if __name__ == "__main__":
    sys.exit(main())
