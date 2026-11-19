"""Référentiels de valeurs utilisés par les règles d'harmonisation.

Ils reprennent les données de référence de db/schema.sql (section 8) :
un test vérifie que les deux restent identiques (tests/test_chargement.py).
Les libellés sont comparés après normalisation (casse, accents, espaces,
« & » lu « and ») : « Information Technology », « INFORMATION technology »
et « information-technology » donnent la même clé.
"""
from datetime import date

# --- Places de cotation : suffixe de ticker -> code_place (suffixes EODHD) ---
# Les pages Wikipedia utilisent les suffixes de Yahoo/Reuters (.DE pour Xetra) :
# on les ramène au suffixe EODHD, qui est l'identifiant de la place dans la base.
SUFFIXE_VERS_PLACE = {
    "US": "US",
    "PA": "PA",
    "XETRA": "XETRA",
    "DE": "XETRA",
    "MI": "MI",
    "MC": "MC",
    "AS": "AS",
    "BR": "BR",
}
PLACES_US = {"US"}
PLACES_ZONE_EURO = {"PA", "XETRA", "MI", "MC", "AS", "BR"}

# --- Indices scrapés : libellé Wikipedia -> code_indice ---
INDICES = {
    "S&P 500": "SP500",
    "SP500": "SP500",
    "CAC 40": "CAC40",
    "Euro Stoxx 50": "SX5E",
    "SX5E": "SX5E",
}
# Place par défaut quand le ticker Wikipedia n'a pas de suffixe.
# Euro Stoxx 50 : pas de défaut, la place ne se devine pas (5 pays possibles).
PLACE_PAR_DEFAUT = {"SP500": "US", "CAC40": "PA", "SX5E": None}
# Ordre de confiance quand un actif figure dans plusieurs indices :
# S&P 500 et CAC 40 donnent un secteur GICS, l'Euro Stoxx 50 un secteur ICB.
PRIORITE_INDICE = {"SP500": 1, "CAC40": 2, "SX5E": 3}

# --- Secteurs : libellé lu -> code GICS à deux chiffres ---
# Les 11 secteurs GICS (anglais et français) et les libellés ICB des pages
# européennes. Un libellé absent de cette liste donne un secteur vide (marqué).
SECTEURS = {
    10: ["Energy", "Énergie", "Oil & Gas", "Oil and Gas"],
    15: ["Materials", "Matériaux", "Basic Materials", "Basic Resources", "Chemicals"],
    20: ["Industrials", "Industrie", "Industrial Goods and Services",
         "Construction and Materials", "Aerospace and Defense"],
    25: ["Consumer Discretionary", "Consommation discrétionnaire", "Consumer Goods",
         "Consumer Services", "Automobiles and Parts", "Retail", "Travel and Leisure"],
    30: ["Consumer Staples", "Consommation de base", "Food and Beverage",
         "Food, Beverage and Tobacco", "Personal Care, Drug and Grocery Stores"],
    35: ["Health Care", "Healthcare", "Santé", "Pharmaceuticals"],
    40: ["Financials", "Finance", "Financial Services", "Banks", "Banking", "Insurance"],
    45: ["Information Technology", "Technologies de l'information", "Technology"],
    50: ["Communication Services", "Services de communication", "Telecommunications",
         "Telecommunication Services", "Media"],
    55: ["Utilities", "Services aux collectivités"],
    60: ["Real Estate", "Immobilier"],
}
SECTEUR_ENERGIE = 10

# --- Pays : code FIPS (GDELT) -> code ISO 3166-1 (base) ---
FIPS_VERS_ISO = {"US": "US", "FR": "FR", "GM": "DE", "IT": "IT", "SP": "ES", "NL": "NL", "BE": "BE"}

# --- Indicateurs : identifiant de série chez la source -> code_indicateur ---
SERIES_INDICATEURS = {
    "VIXCLS": "VIX",
    "DCOILWTICO": "WTI",
    "DCOILBRENTEU": "BRENT",
    "DHHNGSP": "HENRY_HUB",
    "DFF": "TAUX_FED",
    "hicp": "HICP_ZE",  # fichier BCE bce/<horodatage>_hicp.csv
}
INDICATEURS_MENSUELS = {"HICP_ZE"}

# --- ETF suivis : absents des compositions d'indices, ajoutés à l'univers ---
# (EODHD_TICKERS du .env en contient : sans eux, leurs cours seraient rejetés
# comme ACTIF_INCONNU). Pour en suivre un autre, l'ajouter ici.
ETF_SUIVIS = [
    {"symbole": "XLE", "code_place": "US", "nom": "Energy Select Sector SPDR Fund", "energie": True},
]

# --- Domaines de valeurs (identiques aux CHECK de db/schema.sql) ---
PREMIER_JOUR_COURS = date(1990, 1, 1)
PREMIER_JOUR_GDELT = date(2015, 2, 18)  # début de GDELT 2.0
TON_MIN, TON_MAX = -100, 100
GOLDSTEIN_MIN, GOLDSTEIN_MAX = -10, 10

# Précision des colonnes de la base (NUMERIC(p, s)) : nombre de décimales gardées
DECIMALES_PRIX = 6
DECIMALES_VALEUR = 4
DECIMALES_TON = 4
DECIMALES_GOLDSTEIN = 3
LONGUEUR_MAX_NOM = 120
