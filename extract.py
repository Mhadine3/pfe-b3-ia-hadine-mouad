"""
Script d'extraction - PFE B3 Data & IA, ECE Lyon (HADINE Mouad)
Système de signaux de trading explicables par IA

Rapatrie 10 lignes de chacune des 5 sources et les affiche.

Usage :
    python extract.py                      # les 5 sources
    python extract.py rest scraping        # seulement certaines
Sources : rest, fichier, scraping, db, bigdata
"""
import sys

import pandas as pd

from sources import bigdata_gdelt, db_dolthub, fichier_fred_bce, rest_eodhd, scraping_wikipedia

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 20)
pd.set_option("display.max_colwidth", 60)

SOURCES = {
    "rest": ("1. Service web REST - API EODHD", rest_eodhd.fetch),
    "fichier": ("2. Fichier de données - CSV FRED + BCE", fichier_fred_bce.fetch),
    "scraping": ("3. Scraping - compositions d'indices Wikipedia", scraping_wikipedia.fetch),
    "db": ("4. Base de données - DoltHub stocks (SQL)", db_dolthub.fetch),
    "bigdata": ("5. Système big data - GDELT sur BigQuery", bigdata_gdelt.fetch),
}


def main(choix: list[str]) -> int:
    inconnues = [c for c in choix if c not in SOURCES]
    if inconnues:
        print(f"Source(s) inconnue(s) : {inconnues}. Choix possibles : {list(SOURCES)}")
        return 2

    erreurs = 0
    for key in choix or SOURCES:
        titre, fetch = SOURCES[key]
        print(f"\n{'=' * 90}\n{titre}\n{'=' * 90}")
        try:
            print(fetch().to_string(index=False))
        except Exception as e:  # une source en panne ne bloque pas les autres
            erreurs += 1
            print(f"   ERREUR : {type(e).__name__}: {e}")

    total = len(choix or SOURCES)
    print(f"\nTerminé : {total - erreurs}/{total} source(s) OK.")
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
