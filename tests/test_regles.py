"""Tests des règles de nettoyage (aggregation/regles.py) et de la chaîne sans base.

Les règles sont des fonctions pures : aucun fichier, aucune base, aucun réseau.
Lancement : python -m pytest tests/test_regles.py
"""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from aggregation import etapes
from aggregation import regles as R
from aggregation.regles import Domaine

FIXTURES = Path(__file__).parent / "fixtures" / "raw"


def tableau(lignes: list[dict]) -> pd.DataFrame:
    """Petit DataFrame de test, avec les colonnes techniques du lecteur brut."""
    df = pd.DataFrame(lignes, dtype=object)
    df.insert(0, "_ligne", range(2, len(df) + 2))
    return df


# --- Outils de lecture -------------------------------------------------------

@pytest.mark.parametrize("texte, attendu", [
    ("2026-11-12", date(2026, 11, 12)),
    ("2026-11-12 00:00:00", date(2026, 11, 12)),
    ("20261112", date(2026, 11, 12)),
    ("12/11/2026", date(2026, 11, 12)),  # jour/mois/année, jamais mois/jour
    ("2026-13-45", None),
    ("", None),
    (".", None),
])
def test_lire_date(texte, attendu):
    assert R.lire_date(texte) == attendu


def test_lire_date_mensuelle_ramenee_au_premier_du_mois():
    assert R.lire_date("2026-09", mensuel=True) == date(2026, 9, 1)
    assert R.lire_date("2026-09-15", mensuel=True) == date(2026, 9, 1)


@pytest.mark.parametrize("texte, attendu", [
    ("12.5", (12.5, True)), ("12,5", (12.5, True)), ("-36.98", (-36.98, True)),
    (".", (None, True)), ("N/A", (None, True)), ("", (None, True)), ("nan", (None, True)),
    ("abc", (None, False)), ("inf", (None, False)),
])
def test_lire_nombre(texte, attendu):
    assert R.lire_nombre(texte) == attendu


@pytest.mark.parametrize("texte, attendu", [
    ("BRK.B", "BRK-B"), ("brk-b", "BRK-B"), (" aapl ", "AAPL"), ("BF/B", "BF-B"),
    ("nan", None), ("", None), ("AB$C", None),
])
def test_normaliser_symbole(texte, attendu):
    assert R.normaliser_symbole(texte) == attendu


@pytest.mark.parametrize("ticker, source, indice, attendu", [
    ("AAPL.US", "eodhd", None, ("AAPL", "US")),
    ("BRK-B.US", "eodhd", None, ("BRK-B", "US")),
    ("sap.xetra", "eodhd", None, ("SAP", "XETRA")),
    ("VOW3.F", "eodhd", None, (None, None)),          # Francfort hors périmètre
    ("BRK.B", "dolthub", None, ("BRK-B", "US")),
    ("BRK.B", "wikipedia", "SP500", ("BRK-B", "US")),  # le point n'est pas un suffixe
    ("SAP.DE", "wikipedia", "SX5E", ("SAP", "XETRA")),  # suffixe Yahoo -> EODHD
    ("AI", "wikipedia", "CAC40", ("AI", "PA")),        # sans suffixe : place de l'indice
    ("NOKIA.HE", "wikipedia", "SX5E", (None, None)),   # Helsinki hors périmètre
])
def test_decouper_ticker(ticker, source, indice, attendu):
    assert R.decouper_ticker(ticker, source, indice) == attendu


def test_normaliser_libelle_casse_accents_ponctuation():
    assert R.normaliser_libelle("ÉNERGIE") == R.normaliser_libelle("énergie") == "energie"
    assert R.normaliser_libelle("Oil & Gas") == "oil and gas"


# --- 02 nettoyé ----------------------------------------------------------------

def test_lignes_corrompues_isolees_et_entree_inchangee():
    df = tableau([{"_nb_champs": 4, "a": "1"}, {"_nb_champs": 2, "a": "2"},
                  {"_nb_champs": 4, "a": "x�y"}])
    copie = df.copy()
    sortie, impact = R.supprimer_lignes_corrompues(df, 4)
    assert len(sortie) == 1 and impact.lignes_rejetees == 2
    assert impact.motif == "LIGNE_CORROMPUE"
    assert list(impact.rejets["_ligne"]) == [3, 4]
    pd.testing.assert_frame_equal(df, copie)  # fonction pure : l'entrée n'est pas modifiée


def test_doublons_exacts_ignorent_le_numero_de_ligne():
    df = tableau([{"t": "AAPL", "d": "2026-11-11"}, {"t": "AAPL", "d": "2026-11-11"},
                  {"t": "AAPL", "d": "2026-11-12"}])
    sortie, impact = R.supprimer_doublons_exacts(df)
    assert len(sortie) == 2 and impact.motif == "DOUBLON" and impact.rejets["_ligne"].tolist() == [3]


def test_convertir_nombres_rejette_le_texte_et_garde_l_original_dans_les_rejets():
    df = tableau([{"v": "1.5"}, {"v": "2,5"}, {"v": "."}, {"v": "abc"}])
    sortie, impact = R.convertir_nombres(df, ["v"])
    assert sortie["v"].tolist()[:2] == [1.5, 2.5] and pd.isna(sortie["v"].iloc[2])
    assert impact.lignes_rejetees == 1 and impact.rejets["v"].tolist() == ["abc"]
    assert impact.valeurs_modifiees == 1  # une virgule décimale


def test_valeurs_manquantes_supprimer_ou_marquer():
    df = tableau([{"prix": 10.0, "ajuste": 9.0}, {"prix": float("nan"), "ajuste": 1.0},
                  {"prix": 11.0, "ajuste": float("nan")}])
    sortie, impact = R.traiter_valeurs_manquantes(df, ["prix"], ["ajuste"])
    assert len(sortie) == 2  # prix manquant : ligne supprimée
    assert impact.motif == "VALEUR_MANQUANTE" and impact.lignes_rejetees == 1
    assert impact.valeurs_modifiees == 1  # clôture ajustée manquante : gardée, marquée vide


def test_hors_domaine_prix_et_ton():
    df = tableau([{"close": 10.0, "ton": -2.0}, {"close": 0.0, "ton": 1.0},
                  {"close": -5.0, "ton": 1.0}, {"close": 3.0, "ton": 150.0},
                  {"close": 4.0, "ton": float("nan")}])
    sortie, impact = R.rejeter_hors_domaine(df, {"close": Domaine(min=0, min_exclu=True),
                                                 "ton": Domaine(-100, 100)})
    assert sortie["close"].tolist() == [10.0, 4.0]  # le ton vide n'est pas jugé ici
    assert impact.motif == "HORS_DOMAINE" and impact.lignes_rejetees == 3


def test_valeur_negative_acceptee_sans_domaine():
    """RG14 : le WTI a coté -37 $ ; aucune borne n'est imposée aux indicateurs."""
    df = tableau([{"valeur": -36.98}])
    sortie, impact = R.rejeter_hors_domaine(df, {})
    assert len(sortie) == 1 and impact.lignes_rejetees == 0


def test_bougies_incoherentes():
    df = tableau([
        {"open": 10, "high": 12, "low": 9, "close": 11},   # cohérente
        {"open": 10, "high": 9, "low": 12, "close": 10},   # plus haut < plus bas
        {"open": 13, "high": 12, "low": 9, "close": 11},   # ouverture > plus haut
        {"open": 10, "high": 12, "low": 9, "close": 8},    # clôture < plus bas
    ])
    sortie, impact = R.rejeter_bougies_incoherentes(df)
    assert len(sortie) == 1 and impact.motif == "INCOHERENCE_OHLC" and impact.lignes_rejetees == 3


# --- 03 homogène ---------------------------------------------------------------

def test_dates_mixtes_puis_doublon_de_cle():
    """12/11/2026 et 2026-11-12 sont le même jour : le doublon n'apparaît qu'après R08."""
    df = tableau([{"ticker": "AAPL.US", "jour": "2026-11-12"},
                  {"ticker": "AAPL.US", "jour": "12/11/2026"},
                  {"ticker": "AAPL.US", "jour": "2026-13-45"}])
    dates, impact_dates = R.normaliser_dates(df, "jour")
    assert impact_dates.motif == "DATE_INVALIDE" and impact_dates.lignes_rejetees == 1
    assert impact_dates.rejets["jour"].tolist() == ["2026-13-45"]
    assert impact_dates.valeurs_modifiees == 1
    sortie, impact = R.supprimer_doublons_cle(dates, ["ticker", "jour"])
    assert len(sortie) == 1 and impact.motif == "DOUBLON" and sortie["jour"].iloc[0] == date(2026, 11, 12)


def test_dates_mensuelles_bce():
    df = tableau([{"date_observation": "2026-09"}])
    sortie, impact = R.normaliser_dates(df, "date_observation", mensuel=True)
    assert sortie["date_observation"].iloc[0] == date(2026, 9, 1) and impact.valeurs_modifiees == 1


def test_secteurs_referentiel_casse_variable_et_inconnu():
    df = tableau([{"secteur": "Information Technology"}, {"secteur": "information technology"},
                  {"secteur": "FINANCIALS"}, {"secteur": "Oil & Gas"}, {"secteur": "Semi-conducteurs"},
                  {"secteur": None}])
    sortie, impact = R.harmoniser_secteurs(df)
    assert sortie["code_secteur"].tolist()[:4] == [45, 45, 40, 10]
    assert sortie["code_secteur"].iloc[4] is pd.NA and sortie["code_secteur"].iloc[5] is pd.NA
    assert len(sortie) == 6 and impact.motif is None  # marqué vide, pas rejeté
    assert "Semi-conducteurs" in impact.detail


def test_indices_et_tickers_wikipedia():
    df = tableau([{"indice": "S&P 500", "ticker": "BRK.B"}, {"indice": "cac 40", "ticker": "TTE.PA"},
                  {"indice": "Euro Stoxx 50", "ticker": "SAP.DE"}, {"indice": "Dow Jones", "ticker": "KO"}])
    indices, impact_i = R.harmoniser_indices(df)
    assert impact_i.lignes_rejetees == 1 and impact_i.motif == "HORS_PERIMETRE"
    sortie, impact_t = R.harmoniser_tickers(indices, "wikipedia")
    assert sortie["ticker"].tolist() == ["BRK-B.US", "TTE.PA", "SAP.XETRA"]
    assert impact_t.valeurs_modifiees == 2  # BRK.B et SAP.DE réécrits


def test_pays_fips_vers_iso():
    df = tableau([{"pays": "GM"}, {"pays": "gm"}, {"pays": "SP"}, {"pays": "FR"}, {"pays": "UK"}])
    sortie, impact = R.convertir_pays_fips(df)
    assert sortie["code_pays"].tolist() == ["DE", "DE", "ES", "FR"]
    assert impact.motif == "HORS_PERIMETRE" and impact.rejets["pays"].tolist() == ["UK"]


def test_relier_indicateurs():
    df = tableau([{"serie": "VIXCLS"}, {"serie": "hicp"}, {"serie": "INCONNUE"}])
    sortie, impact = R.relier_indicateurs(df)
    assert sortie["code_indicateur"].tolist() == ["VIX", "HICP_ZE"] and impact.lignes_rejetees == 1


def test_convertir_types_compte_les_arrondis():
    df = tableau([{"volume": 10.0, "prix": 1.1234567}, {"volume": 11.6, "prix": 2.5}])
    sortie, impact = R.convertir_types(df, entiers=["volume"], decimales={"prix": 6})
    assert sortie["volume"].tolist() == [10, 12] and str(sortie["volume"].dtype) == "int64"
    assert sortie["prix"].tolist() == [1.123457, 2.5]
    assert impact.valeurs_modifiees == 2


def test_nettoyer_textes():
    df = tableau([{"nom": "  LVMH   Moët Hennessy "}, {"nom": "x" * 200}])
    sortie, impact = R.nettoyer_textes(df, ["nom"], longueur_max=120)
    assert sortie["nom"].iloc[0] == "LVMH Moët Hennessy" and len(sortie["nom"].iloc[1]) == 120
    assert impact.valeurs_modifiees == 2


# --- 04 agrégé -----------------------------------------------------------------

def test_filtrer_periode_n_est_pas_un_rejet():
    df = tableau([{"jour": date(2020, 12, 31)}, {"jour": date(2021, 1, 4)}])
    sortie, impact = R.filtrer_periode(df, "jour", date(2021, 1, 1))
    assert len(sortie) == 1 and impact.motif is None and impact.lignes_rejetees == 0


def test_relier_actifs():
    df = tableau([{"ticker": "AAPL.US"}, {"ticker": "ZZZZ.US"}])
    sortie, impact = R.relier_actifs(df, {"AAPL.US"})
    assert len(sortie) == 1 and impact.motif == "ACTIF_INCONNU" and "ZZZZ.US" in impact.detail


def univers_test() -> pd.DataFrame:
    return pd.DataFrame([
        {"code_indice": "SX5E", "symbole": "TTE", "code_place": "PA", "ticker": "TTE.PA",
         "entreprise": "TotalEnergies SE", "code_secteur": pd.NA},
        {"code_indice": "CAC40", "symbole": "TTE", "code_place": "PA", "ticker": "TTE.PA",
         "entreprise": "TotalEnergies", "code_secteur": 10},
        {"code_indice": "SP500", "symbole": "AAPL", "code_place": "US", "ticker": "AAPL.US",
         "entreprise": "Apple", "code_secteur": 45},
        {"code_indice": "SX5E", "symbole": "SAP", "code_place": "XETRA", "ticker": "SAP.XETRA",
         "entreprise": "SAP", "code_secteur": 45},
    ])


def test_fusionner_actifs_priorite_cac40_sur_eurostoxx():
    sortie, impact = R.fusionner_actifs(univers_test())
    assert len(sortie) == 3 and impact.valeurs_modifiees == 1
    tte = sortie[sortie["ticker"] == "TTE.PA"].iloc[0]
    assert tte["entreprise"] == "TotalEnergies" and tte["code_secteur"] == 10


def test_etf_ajoutes_une_seule_fois_et_marches():
    actifs, _ = R.fusionner_actifs(univers_test())
    avec_etf, impact = R.ajouter_etf_suivis(actifs)
    assert impact.valeurs_modifiees == 1 and "XLE.US" in set(avec_etf["ticker"])
    deux_fois, impact2 = R.ajouter_etf_suivis(avec_etf)
    assert len(deux_fois) == len(avec_etf) and impact2.valeurs_modifiees == 0

    sortie, _ = R.affecter_marches(avec_etf)
    marche = dict(zip(sortie["ticker"], sortie["code_marche"]))
    assert marche == {"TTE.PA": "ENERGIE", "AAPL.US": "US", "SAP.XETRA": "EU", "XLE.US": "ENERGIE"}
    assert dict(zip(sortie["ticker"], sortie["type_actif"]))["XLE.US"] == "ETF"


# --- La chaîne complète sur les fixtures, sans base -------------------------------

def test_derniers_fichiers_bruts():
    fred = etapes.derniers_fichiers(FIXTURES, "fred")
    assert [p.name for p in fred if "VIXCLS" in p.name] == ["20261116T080000_VIXCLS.csv"]
    assert len(fred) == 5
    assert etapes.derniers_fichiers(FIXTURES, "wikipedia")[0].name == "20261116T080000_composition.csv"
    with pytest.raises(etapes.DonneesAbsentes):
        etapes.derniers_fichiers(FIXTURES, "inexistante")


def test_lecteur_brut_repere_la_ligne_tronquee():
    df, nb = etapes.lire_csv_brut(FIXTURES / "wikipedia" / "20261116T080000_composition.csv")
    assert nb == 4
    tronquee = df[df["_nb_champs"] != 4]
    assert tronquee["ticker"].tolist() == ["BNP.PA"]


@pytest.fixture(scope="module")
def chaine_fixtures(tmp_path_factory):
    chaine = etapes.Chaine("test", FIXTURES, tmp_path_factory.mktemp("etapes"),
                           depuis=date(2021, 1, 1), aujourdhui=date(2026, 11, 17))
    contexte = etapes.Contexte()
    sorties = {s: etapes.executer_chaine(chaine, s, contexte)
               for s in ["wikipedia", "fred", "bce", "dolthub", "eodhd", "gdelt"]}
    chaine.ecrire_impacts()
    return chaine, sorties


def test_chaine_ecrit_un_fichier_par_etape(chaine_fixtures):
    chaine, _ = chaine_fixtures
    for phase in ["01_brut", "02_nettoye", "03_homogene", "04_agrege", "05_final"]:
        assert any((chaine.dossier / phase).iterdir()), phase
    assert (chaine.dossier / "impacts.csv").exists() and (chaine.dossier / "impacts.md").exists()
    assert (chaine.dossier / "rejets" / "eodhd.csv").exists()


def test_chaine_eodhd_rejets_par_motif(chaine_fixtures):
    chaine, sorties = chaine_fixtures
    assert chaine.rejets_par_motif("eodhd") == {
        "DOUBLON": 2, "LIGNE_CORROMPUE": 1, "VALEUR_MANQUANTE": 1, "HORS_DOMAINE": 1,
        "INCOHERENCE_OHLC": 1, "DATE_INVALIDE": 1, "HORS_PERIMETRE": 1, "ACTIF_INCONNU": 1}
    cours = sorties["eodhd"].tables["cours_quotidien_eodhd"]
    assert len(cours) == 21 and not cours.duplicated(["ticker", "jour"]).any()
    assert (cours[["ouverture", "plus_haut", "plus_bas", "cloture"]] > 0).all().all()
    assert ((cours["plus_bas"] <= cours["cloture"]) & (cours["cloture"] <= cours["plus_haut"])).all()
    assert cours["jour"].min() >= date(2021, 1, 1)  # option --depuis


def test_chaine_harmonise_les_trois_sources_de_tickers(chaine_fixtures):
    _, sorties = chaine_fixtures
    univers = set(sorties["wikipedia"].tables["actif"]["ticker"])
    assert {"BRK-B.US", "SAP.XETRA", "TTE.PA", "XLE.US"} <= univers
    dolthub = set(sorties["dolthub"].tables["cours_quotidien_dolthub"]["ticker"])
    eodhd = set(sorties["eodhd"].tables["cours_quotidien_eodhd"]["ticker"])
    assert "BRK-B.US" in dolthub and {"TTE.PA", "XLE.US"} <= eodhd  # tte.pa, xle.us en minuscules
    assert (dolthub | eodhd) <= univers


def test_chaine_macro_et_sentiment(chaine_fixtures):
    _, sorties = chaine_fixtures
    fred = sorties["fred"].tables["observation_indicateur_fred"]
    assert 99.99 not in set(fred["valeur"])            # ancien fichier VIXCLS ignoré
    assert not fred.duplicated(["code_indicateur", "date_observation"]).any()
    bce = sorties["bce"].tables["observation_indicateur_bce"]
    assert all(d.day == 1 for d in bce["date_observation"]) and len(bce) == 5
    gdelt = sorties["gdelt"].tables["sentiment_quotidien"]
    assert set(gdelt["code_pays"]) == {"US", "FR", "DE", "ES", "IT"}
    assert gdelt["ton_moyen"].isna().sum() == 1  # ton manquant : marqué vide, ligne gardée
    assert gdelt["ton_moyen"].dropna().between(-100, 100).all()
