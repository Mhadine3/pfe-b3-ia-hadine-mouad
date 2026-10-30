"""Tests des règles d'agrégation. Lancement : python -m pytest"""
import pandas as pd
import pytest

from aggregation import regles
from aggregation.chargement import masquer

AUJOURD_HUI = pd.Timestamp("2026-10-30")


def cours(**valeurs) -> pd.DataFrame:
    ligne = {"ticker": "XOM.US", "date": "2026-10-29", "ouverture": 100, "haut": 110,
             "bas": 95, "cloture": 105, "volume": 1000}
    return pd.DataFrame([ligne | valeurs])


@pytest.mark.parametrize(
    "brut, indice, attendu",
    [
        ("AAPL", "SP500", "AAPL.US"),
        ("BRK.B", "SP500", "BRK-B.US"),
        ("TTE.PA", "CAC40", "TTE.PA"),
        ("ADS.DE", "ESTX50", "ADS.XETRA"),
        ("ADYEN.AS", "ESTX50", "ADYEN.AS"),
    ],
)
def test_ticker_au_format_eodhd(brut, indice, attendu):
    assert regles.normaliser_ticker(brut, indice)["ticker"] == attendu


def test_symbole_dolthub_garde_le_point():
    assert regles.normaliser_ticker("BRK.B", "SP500")["symbole_dolthub"] == "BRK.B"


@pytest.mark.parametrize(
    "brut, indice",
    [("X'; DROP TABLE actif;--", "SP500"), ("ABC.ZZ", "CAC40"), ("nan", "ESTX50")],
)
def test_ticker_dangereux_ou_inconnu_refuse(brut, indice):
    assert regles.normaliser_ticker(brut, indice) is None


@pytest.mark.parametrize(
    "brut, attendu",
    [("Financial Services", "Financials"), ("Healthcare", "Health Care"),
     ("Energy", "Energy"), ("Inconnu", None), (None, None)],
)
def test_secteurs_ramenes_au_gics(brut, attendu):
    assert regles.normaliser_secteur(brut) == attendu


def test_univers_sans_doublon_avec_deux_compositions():
    brut = pd.DataFrame(
        [
            {"indice": "CAC 40", "ticker": "TTE.PA", "entreprise": "TotalEnergies", "secteur": "Energy"},
            {"indice": "Euro Stoxx 50", "ticker": "TTE.PA", "entreprise": "TotalEnergies", "secteur": "Energy"},
            {"indice": "S&P 500", "ticker": "AAPL", "entreprise": "Apple",
             "secteur": "Information Technology"},
            {"indice": "CAC 40", "ticker": "???", "entreprise": "Erreur", "secteur": "Energy"},
        ]
    )
    actifs, compositions, rejets = regles.construire_univers(brut)
    assert actifs["ticker"].tolist() == ["AAPL.US", "SPY.US", "TTE.PA", "XLE.US"]
    assert compositions[compositions["ticker"] == "TTE.PA"]["indice"].tolist() == ["CAC40", "ESTX50"]
    assert rejets == {"ticker non reconnu": 1}
    marches = dict(zip(actifs["ticker"], actifs["marche"]))
    assert marches == {"AAPL.US": "US", "SPY.US": "US", "TTE.PA": "ENERGIE", "XLE.US": "ENERGIE"}


def test_cours_valide_garde():
    propre, rejets = regles.nettoyer_cours(cours(), AUJOURD_HUI)
    assert len(propre) == 1 and not rejets


@pytest.mark.parametrize(
    "valeurs, motif",
    [
        ({"date": "pas une date"}, "date illisible"),
        ({"date": "2030-01-01"}, "date future"),
        ({"cloture": None}, "prix manquant"),
        ({"ouverture": 0}, "prix négatif ou nul"),
        ({"haut": 90}, "haut inférieur au bas"),
        ({"cloture": 150}, "clôture hors de la fourchette du jour"),
        ({"volume": -1}, "volume négatif"),
    ],
)
def test_cours_corrompus_rejetes(valeurs, motif):
    propre, rejets = regles.nettoyer_cours(cours(**valeurs), AUJOURD_HUI)
    assert propre.empty and rejets == {motif: 1}


def test_doublon_garde_la_derniere_ligne():
    brut = pd.concat([cours(cloture=100), cours(cloture=105)], ignore_index=True)
    propre, rejets = regles.nettoyer_cours(brut, AUJOURD_HUI)
    assert propre["cloture"].tolist() == [105] and rejets == {"doublon": 1}


def test_split_ne_cree_pas_de_chute():
    serie = pd.DataFrame(
        {"date": pd.to_datetime(["2020-08-28", "2020-08-31"]), "cloture": [499.23, 129.04],
         "volume": [46907479, 225702688]}
    )
    evenements = pd.DataFrame(
        {"date": pd.to_datetime(["2020-08-31"]), "type": ["split"], "valeur": [4.0]}
    )
    resultat = regles.ajuster_serie(serie, evenements)
    assert resultat["cloture_ajustee"].tolist() == pytest.approx([124.8075, 129.04])
    assert resultat["volume_ajuste"].tolist() == [187629916, 225702688]


def test_dividende_ajuste_seulement_le_passe():
    serie = pd.DataFrame(
        {"date": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-05"]),
         "cloture": [100.0, 100.0, 98.0], "volume": [1, 1, 1]}
    )
    evenements = pd.DataFrame(
        {"date": pd.to_datetime(["2026-01-05"]), "type": ["dividende"], "valeur": [2.0]}
    )
    resultat = regles.ajuster_serie(serie, evenements)
    assert resultat["cloture_ajustee"].tolist() == pytest.approx([98.0, 98.0, 98.0])


def test_dividende_futur_ignore():
    serie = pd.DataFrame({"date": pd.to_datetime(["2026-01-02"]), "cloture": [100.0], "volume": [1]})
    evenements = pd.DataFrame(
        {"date": pd.to_datetime(["2026-02-01"]), "type": ["dividende"], "valeur": [2.0]}
    )
    assert regles.ajuster_serie(serie, evenements)["cloture_ajustee"].tolist() == [100.0]


def test_observations_sans_valeur_retirees():
    brut = pd.DataFrame(
        {"indicateur": ["vix", "vix", "vix"],
         "date": ["2026-10-28", "2026-10-29", "2026-10-29"], "valeur": [None, 17, 18]}
    )
    propre, rejets = regles.nettoyer_observations(brut)
    assert propre["valeur"].tolist() == [18]
    assert rejets == {"date ou valeur manquante": 1, "doublon": 1}


def test_sentiment_hors_perimetre_rejete():
    brut = pd.DataFrame(
        {"date_sentiment": ["2026-10-29"] * 3, "code_pays": ["FR", "CH", "US"],
         "nb_evenements": [10, 10, 10], "nb_mentions": [5, 5, 5],
         "ton_moyen": [-1.5, 2.0, 500.0], "goldstein_moyen": [0.5, 0.5, 0.5]}
    )
    propre, rejets = regles.nettoyer_sentiment(brut, {"FR", "US"})
    assert propre["code_pays"].tolist() == ["FR"]
    assert rejets == {"pays hors périmètre": 1, "ton hors bornes": 1}


def test_cle_api_masquee():
    message = "403 for url: https://eodhd.com/api/eod/X?api_token=secret123&fmt=json"
    assert "secret123" not in masquer(message)
