"""2. FICHIER DE DONNÉES : CSV FRED (Fed de St. Louis) et BCE.

- FRED : VIX, pétrole WTI et Brent, gaz Henry Hub, taux de la Fed
- BCE  : inflation de la zone euro (HICP, variation annuelle)

Les CSV sont gardés tels que téléchargés (toutes les valeurs lues en texte,
"." de FRED compris) : le nettoyage est le travail de l'agrégation.
Si FICHIERS_DIR est renseigné dans .env, les CSV sont lus dans ce dossier
au lieu d'être téléchargés (utile hors connexion) : <SERIE>.csv et hicp.csv.

Fichiers bruts produits : fred/<horodatage>_<SERIE>.csv et bce/<horodatage>_hicp.csv
"""
import io
from pathlib import Path

import pandas as pd

from .common import Lot, SourceError, env, get_http, session

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
FRED_SERIES = {
    "VIXCLS": "vix",
    "DCOILWTICO": "petrole_wti",
    "DCOILBRENTEU": "petrole_brent",
    "DHHNGSP": "gaz_henry_hub",
    "DFF": "taux_fed",
}

BCE_URL = (
    "https://data-api.ecb.europa.eu/service/data/ICP/"
    "M.U2.N.000000.4.ANR?format=csvdata"
)


def obtenir_contenu(url: str, nom_fichier: str) -> bytes:
    """Contenu brut du fichier : téléchargé, ou lu dans FICHIERS_DIR."""
    dossier = env("FICHIERS_DIR")
    if dossier:
        chemin = Path(dossier) / nom_fichier
        if not chemin.exists():
            raise SourceError(f"fichier introuvable : {chemin}")
        return chemin.read_bytes()
    return get_http(session(), url, f"téléchargement de {nom_fichier}").content


def lire_csv(contenu: bytes, nom_fichier: str, colonnes_attendues: list[str]) -> pd.DataFrame:
    """Lit un CSV en texte et vérifie son format. Le message nomme le fichier."""
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SourceError(f"{nom_fichier} : encodage inattendu (UTF-8 attendu)") from None
    try:
        df = pd.read_csv(io.StringIO(texte), dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise SourceError(f"{nom_fichier} : format CSV illisible ({exc})") from None

    manquantes = [c for c in colonnes_attendues if c not in df.columns]
    if manquantes:
        raise SourceError(
            f"{nom_fichier} : format inattendu, colonnes absentes {manquantes} "
            f"(colonnes lues : {list(df.columns)[:6]})"
        )
    if df.empty:
        raise SourceError(f"{nom_fichier} : fichier vide")
    return df


def collecter_fred() -> list[Lot]:
    lots = []
    for series in FRED_SERIES:
        nom_fichier = f"{series}.csv"
        contenu = obtenir_contenu(FRED_URL.format(series=series), nom_fichier)
        df = lire_csv(contenu, nom_fichier, [series])
        # 1re colonne = date ("observation_date" ou "DATE" selon la version de FRED)
        if df.columns[0] == series:
            raise SourceError(f"{nom_fichier} : format inattendu, pas de colonne date")
        lots.append(("fred", series, df))
    return lots


def collecter_bce() -> list[Lot]:
    contenu = obtenir_contenu(BCE_URL, "hicp.csv")
    df = lire_csv(contenu, "hicp.csv", ["TIME_PERIOD", "OBS_VALUE"])
    return [("bce", "hicp", df)]


def collecter(depuis: str | None = None, apercu: bool = False) -> list[Lot]:
    # Les fichiers sont petits (quelques milliers de lignes) : on garde
    # l'historique complet, le filtre de date se fait à l'agrégation.
    return collecter_fred() + collecter_bce()


if __name__ == "__main__":
    for dossier, nom, df in collecter():
        print(f"{dossier}/{nom} : {len(df)} lignes", df.tail(5).to_string(index=False), sep="\n")
