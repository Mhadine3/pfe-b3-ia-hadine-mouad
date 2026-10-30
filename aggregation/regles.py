"""Règles d'agrégation : nettoyage et harmonisation des 5 sources.

Fonctions pures, sans réseau ni base de données, couvertes par tests/test_regles.py.
Chaque fonction de nettoyage renvoie les lignes gardées et un Counter {motif: nb rejets}.
"""
import re
from collections import Counter

import numpy as np
import pandas as pd

INDICES = {"S&P 500": "SP500", "CAC 40": "CAC40", "Euro Stoxx 50": "ESTX50"}

# suffixe Wikipedia -> (suffixe EODHD, pays de cotation en code FIPS)
BOURSES = {
    "PA": ("PA", "FR"),
    "DE": ("XETRA", "GM"),
    "AS": ("AS", "NL"),
    "MI": ("MI", "IT"),
    "MC": ("MC", "SP"),
    "BR": ("BR", "BE"),
    "HE": ("HE", "FI"),
}

# Les 3 pages Wikipedia n'utilisent pas la même nomenclature : tout est ramené au GICS.
SECTEURS = {
    "Financial Services": "Financials",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Services": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Technology": "Information Technology",
    "Healthcare": "Health Care",
    "Basic Materials": "Materials",
    "Communication": "Communication Services",
}
SECTEURS_GICS = {
    "Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy",
    "Financials", "Health Care", "Industrials", "Information Technology", "Materials",
    "Real Estate", "Utilities",
}

# ETF suivis en plus des indices (le besoin couvre « actions, ETF et énergie »)
ETF = [
    {"ticker": "XLE.US", "symbole_dolthub": "XLE", "nom": "Energy Select Sector SPDR ETF",
     "secteur": "Energy"},
    {"ticker": "SPY.US", "symbole_dolthub": "SPY", "nom": "SPDR S&P 500 ETF", "secteur": None},
]

_US = re.compile(r"^[A-Z0-9]+(\.[A-Z]+)?$")
_EUROPE = re.compile(r"^[A-Z0-9-]+\.[A-Z]+$")
TOLERANCE_CLOTURE = 0.01  # arrondis des fournisseurs sur haut/bas
TON_MAX = 100  # GDELT : AvgTone est borné entre -100 et +100


def normaliser_secteur(brut: object) -> str | None:
    if not isinstance(brut, str):
        return None
    secteur = SECTEURS.get(brut.strip(), brut.strip())
    return secteur if secteur in SECTEURS_GICS else None


def normaliser_ticker(brut: str, indice: str) -> dict | None:
    """Ramène un ticker Wikipedia au format EODHD. None si le format n'est pas reconnu.

    Le contrôle par expression régulière protège aussi les requêtes SQL DoltHub,
    car ces symboles viennent d'une page web.
    """
    brut = brut.strip().upper()
    if indice == "SP500":
        if not _US.match(brut):
            return None
        return {
            "ticker": f"{brut.replace('.', '-')}.US",  # BRK.B -> BRK-B.US
            "symbole_dolthub": brut,
            "bourse": "US",
            "devise": "USD",
            "code_pays": "US",
        }
    if not _EUROPE.match(brut):
        return None
    racine, suffixe = brut.rsplit(".", 1)
    if suffixe not in BOURSES:
        return None
    bourse, pays = BOURSES[suffixe]
    return {
        "ticker": f"{racine}.{bourse}",
        "symbole_dolthub": None,
        "bourse": bourse,
        "devise": "EUR",
        "code_pays": pays,
    }


def _marche(secteur: str | None, pays: str) -> str:
    if secteur == "Energy":
        return "ENERGIE"
    return "US" if pays == "US" else "FR_EU"


def construire_univers(brut: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, Counter]:
    """Transforme le scraping en deux tables : actifs (sans doublon) et compositions.

    Une valeur présente dans le CAC 40 et l'Euro Stoxx 50 donne un seul actif et
    deux lignes de composition.
    """
    rejets = Counter()
    actifs, compositions = [], []
    for ligne in brut.itertuples(index=False):
        indice = INDICES[ligne.indice]
        info = normaliser_ticker(str(ligne.ticker), indice)
        if info is None:
            rejets["ticker non reconnu"] += 1
            continue
        secteur = normaliser_secteur(ligne.secteur)
        if secteur is None:
            rejets["secteur inconnu (actif gardé)"] += 1
        actifs.append(
            info
            | {
                "nom": str(ligne.entreprise).strip(),
                "type_actif": "action",
                "secteur": secteur,
                "marche": _marche(secteur, info["code_pays"]),
            }
        )
        compositions.append({"indice": indice, "ticker": info["ticker"]})

    for etf in ETF:
        actifs.append(
            etf
            | {
                "bourse": "US",
                "devise": "USD",
                "code_pays": "US",
                "type_actif": "etf",
                "marche": _marche(etf["secteur"], "US"),
            }
        )

    df_actifs = pd.DataFrame(actifs)
    # La première page lue l'emporte, mais un secteur connu passe avant un secteur vide.
    df_actifs = (
        df_actifs.sort_values("secteur", key=lambda s: s.isna(), kind="stable")
        .drop_duplicates("ticker")
        .sort_values("ticker")
        .reset_index(drop=True)
    )
    df_compo = pd.DataFrame(compositions).drop_duplicates(ignore_index=True)
    return df_actifs, df_compo, rejets


def nettoyer_cours(brut: pd.DataFrame, aujourd_hui: pd.Timestamp) -> tuple[pd.DataFrame, Counter]:
    """Attend ticker, date, ouverture, haut, bas, cloture, volume."""
    df = brut.copy()
    prix = ["ouverture", "haut", "bas", "cloture"]
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in prix + ["volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    rejets = Counter()

    def retirer(masque: pd.Series, motif: str) -> None:
        nonlocal df
        if masque.any():
            rejets[motif] += int(masque.sum())
            df = df[~masque]

    retirer(df["date"].isna(), "date illisible")
    retirer(df["date"] > aujourd_hui, "date future")
    retirer(df[prix].isna().any(axis=1), "prix manquant")
    retirer((df[prix] <= 0).any(axis=1), "prix négatif ou nul")
    retirer(df["haut"] < df["bas"], "haut inférieur au bas")
    retirer(
        (df["cloture"] > df["haut"] * (1 + TOLERANCE_CLOTURE))
        | (df["cloture"] < df["bas"] * (1 - TOLERANCE_CLOTURE)),
        "clôture hors de la fourchette du jour",
    )
    retirer(df["volume"] < 0, "volume négatif")

    doublons = df.duplicated(["ticker", "date"], keep="last")
    retirer(doublons, "doublon")
    return df.reset_index(drop=True), rejets


def ajuster_serie(cours: pd.DataFrame, evenements: pd.DataFrame) -> pd.DataFrame:
    """Calcule cloture_ajustee et volume_ajuste pour un actif, en remontant le temps.

    cours : date, cloture, volume. evenements : date, type (split/dividende), valeur.
    Sans cela, un split 4:1 apparaîtrait comme une chute de 75 % du cours. Les dividendes
    sont comparés à la clôture ajustée des splits, car DoltHub les exprime le plus souvent
    dans la base de titres actuelle. Ce n'est pas systématique : voir « Limites connues »
    dans docs/modele_donnees.md.
    """
    serie = cours.sort_values("date").reset_index(drop=True)
    dates = serie["date"].to_numpy()
    cloture = serie["cloture"].to_numpy(dtype=float)

    facteur_split = np.ones(len(serie))
    for ligne in evenements[evenements["type"] == "split"].itertuples():
        facteur_split[dates < np.datetime64(ligne.date)] /= float(ligne.valeur)
    cloture_split = cloture * facteur_split

    facteur_dividende = np.ones(len(serie))
    for ligne in evenements[evenements["type"] == "dividende"].itertuples():
        i = int(np.searchsorted(dates, np.datetime64(ligne.date)))
        if 0 < i < len(serie):  # il faut une clôture la veille et un cours après
            facteur = 1 - float(ligne.valeur) / cloture_split[i - 1]
            if facteur > 0:
                facteur_dividende[:i] *= facteur

    serie["cloture_ajustee"] = cloture_split * facteur_dividende
    serie["volume_ajuste"] = (
        pd.to_numeric(serie["volume"], errors="coerce") / facteur_split
    ).round()
    return serie


def nettoyer_observations(brut: pd.DataFrame) -> tuple[pd.DataFrame, Counter]:
    """Attend indicateur, date, valeur. Les trous de séries (jours fériés) ne sont pas des erreurs."""
    df = brut.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["valeur"] = pd.to_numeric(df["valeur"], errors="coerce")
    rejets = Counter()
    masque = df["date"].isna() | df["valeur"].isna()
    if masque.any():
        rejets["date ou valeur manquante"] = int(masque.sum())
    df = df[~masque]
    doublons = df.duplicated(["indicateur", "date"], keep="last")
    if doublons.any():
        rejets["doublon"] = int(doublons.sum())
    return df[~doublons].reset_index(drop=True), rejets


def nettoyer_sentiment(brut: pd.DataFrame, pays: set[str]) -> tuple[pd.DataFrame, Counter]:
    """Attend date_sentiment, code_pays, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen."""
    df = brut.copy()
    df["date_sentiment"] = pd.to_datetime(df["date_sentiment"], errors="coerce")
    rejets = Counter()
    masques = {
        "pays hors périmètre": ~df["code_pays"].isin(pays),
        "agrégat incomplet": df[["date_sentiment", "ton_moyen", "goldstein_moyen"]].isna().any(axis=1),
        "ton hors bornes": df["ton_moyen"].abs() > TON_MAX,
    }
    garder = pd.Series(True, index=df.index)
    for motif, masque in masques.items():
        nouveaux = garder & masque
        if nouveaux.any():
            rejets[motif] = int(nouveaux.sum())
            garder &= ~masque
    return df[garder].reset_index(drop=True), rejets
