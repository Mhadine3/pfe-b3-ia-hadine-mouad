"""Tests de la collecte (extract.py et sources/), sans réseau.

Les appels aux vraies API sont remplacés par des fonctions de test (monkeypatch).
Lancement : python -m pytest tests/test_extraction.py
"""
import logging
from types import SimpleNamespace

import pandas as pd
import pytest

import extract
from sources import bigdata_gdelt, db_dolthub, fichier_fred_bce, rest_eodhd, scraping_wikipedia
from sources.common import SourceError


@pytest.fixture
def dossiers(tmp_path, monkeypatch):
    """data/raw et logs redirigés vers un dossier temporaire."""
    monkeypatch.setattr(extract, "DOSSIER_RAW", tmp_path / "raw")
    monkeypatch.setattr(extract, "DOSSIER_LOGS", tmp_path / "logs")
    yield tmp_path
    for h in list(logging.getLogger().handlers):  # ferme le fichier journal
        logging.getLogger().removeHandler(h)
        h.close()


def source_ok(args):
    return [("wikipedia", "composition", pd.DataFrame({"indice": ["CAC 40"], "ticker": ["TTE"],
                                                        "entreprise": ["TotalEnergies"],
                                                        "secteur": ["Energy"]}))]


def source_en_panne(args):
    raise SourceError("source de test indisponible")


def source_qui_plante(args):
    raise ZeroDivisionError("bug imprévu")


def contenu_journal(dossier) -> str:
    return "".join(p.read_text(encoding="utf-8") for p in (dossier / "logs").glob("*.log"))


# --- 6. Sauvegarde ----------------------------------------------------------

def test_sauvegarde_horodatee_dans_data_raw(dossiers):
    df = pd.DataFrame({"a": [1, 2]})
    chemin = extract.sauvegarder_brut("eodhd", "eod", df, "20261117T101500")
    assert chemin == dossiers / "raw" / "eodhd" / "20261117T101500_eod.csv"
    assert pd.read_csv(chemin)["a"].tolist() == [1, 2]


def test_sauvegarde_jamais_ecrasee(dossiers):
    chemin = extract.sauvegarder_brut("eodhd", "eod", pd.DataFrame({"a": [1]}), "20261117T101500")
    with pytest.raises(SourceError, match="non écrasé"):
        extract.sauvegarder_brut("eodhd", "eod", pd.DataFrame({"a": [999]}), "20261117T101500")
    assert pd.read_csv(chemin)["a"].tolist() == [1]  # le premier fichier est intact


def test_deux_executions_deux_fichiers(dossiers, monkeypatch):
    monkeypatch.setattr(extract, "SOURCES", {"scraping": source_ok})
    heures = iter(["20261117T100000", "20261117T110000"])

    class FausseDate:
        @staticmethod
        def now():
            return SimpleNamespace(strftime=lambda fmt: next(heures))

    monkeypatch.setattr(extract, "datetime", FausseDate)
    assert extract.main(["scraping"]) == 0
    assert extract.main(["scraping"]) == 0
    fichiers = sorted(p.name for p in (dossiers / "raw" / "wikipedia").iterdir())
    assert fichiers == ["20261117T100000_composition.csv", "20261117T110000_composition.csv"]


def test_apercu_ne_sauvegarde_rien(dossiers, monkeypatch, capsys):
    monkeypatch.setattr(extract, "SOURCES", {"scraping": source_ok})
    assert extract.main(["--apercu"]) == 0
    assert not (dossiers / "raw").exists()
    assert "TotalEnergies" in capsys.readouterr().out


# --- 4. et 5. Erreurs, bilan et code de sortie ------------------------------

def test_source_en_panne_les_autres_continuent(dossiers, monkeypatch):
    monkeypatch.setattr(extract, "SOURCES", {
        "rest": source_en_panne, "fichier": source_qui_plante, "scraping": source_ok,
    })
    code = extract.main([])
    assert code == 1
    assert len(list((dossiers / "raw" / "wikipedia").glob("*_composition.csv"))) == 1
    journal = contenu_journal(dossiers)
    assert "rest : ÉCHEC : source de test indisponible" in journal
    assert "ZeroDivisionError" in journal  # erreur imprévue : trace complète
    assert "1/3 source(s) OK, 2 échec(s) (rest, fichier)" in journal


def test_code_sortie_zero_si_tout_va_bien(dossiers, monkeypatch):
    monkeypatch.setattr(extract, "SOURCES", {"scraping": source_ok})
    assert extract.main([]) == 0


def test_secret_absent_du_journal(dossiers, monkeypatch):
    secret = "CleTresSecrete987"
    monkeypatch.setenv("EODHD_API_KEY", secret)
    monkeypatch.setenv("DATABASE_URL", "postgresql://utilisateur:MotDePasse42@localhost/pfe")

    def source_bavarde(args):
        logging.getLogger("urllib3").warning("GET /api/eod/AAPL.US?api_token=%s&fmt=json", secret)
        raise RuntimeError(f"connexion refusée pour {secret} et MotDePasse42")

    monkeypatch.setattr(extract, "SOURCES", {"rest": source_bavarde})
    assert extract.main([]) == 1
    journal = contenu_journal(dossiers)
    assert "RuntimeError" in journal
    assert secret not in journal
    assert "MotDePasse42" not in journal


# --- Erreurs prévues par source ---------------------------------------------

def test_scraping_zero_element_leve_source_error():
    html = "<html><body><p>Page en travaux, plus de tableau</p></body></html>"
    with pytest.raises(SourceError, match="zéro élément"):
        scraping_wikipedia.extraire_composition(html, "CAC 40")


def test_scraping_tableau_lu():
    html = """<table class="wikitable"><tr><th>Ticker</th><th>Company</th><th>Sector</th></tr>
              <tr><td>TTE</td><td>TotalEnergies</td><td>Energy</td></tr></table>"""
    df = scraping_wikipedia.extraire_composition(html, "CAC 40")
    assert list(df.columns) == ["indice", "ticker", "entreprise", "secteur"]
    assert df.iloc[0]["entreprise"] == "TotalEnergies"


def test_fichier_absent_nomme_le_fichier(tmp_path, monkeypatch):
    monkeypatch.setenv("FICHIERS_DIR", str(tmp_path))
    with pytest.raises(SourceError, match="VIXCLS.csv"):
        fichier_fred_bce.collecter_fred()


def test_fichier_format_inattendu_nomme_le_fichier():
    with pytest.raises(SourceError, match="hicp.csv : format inattendu"):
        fichier_fred_bce.lire_csv(b"a,b\n1,2\n", "hicp.csv", ["TIME_PERIOD", "OBS_VALUE"])


def test_fichier_fred_garde_tel_quel(tmp_path, monkeypatch):
    monkeypatch.setenv("FICHIERS_DIR", str(tmp_path))
    for serie in fichier_fred_bce.FRED_SERIES:
        (tmp_path / f"{serie}.csv").write_text(f"observation_date,{serie}\n2024-01-02,.\n2024-01-03,13.2\n")
    lots = fichier_fred_bce.collecter_fred()
    assert [nom for _, nom, _ in lots] == list(fichier_fred_bce.FRED_SERIES)
    assert lots[0][2]["VIXCLS"].tolist() == [".", "13.2"]  # "." conservé : c'est du brut


def test_rest_quota_429_message_clair(monkeypatch):
    reponse = SimpleNamespace(status_code=429)
    http = SimpleNamespace(get=lambda *a, **k: reponse)
    with pytest.raises(SourceError, match="quota dépassé"):
        rest_eodhd.telecharger_ticker(http, "jeton", "AAPL.US", "2024-01-01")


def test_rest_un_ticker_refuse_les_autres_gardes(monkeypatch):
    def faux_ticker(http, token, ticker, depuis):
        if ticker == "TTE.PA":
            raise SourceError("EODHD TTE.PA : accès refusé (HTTP 403)")
        return pd.DataFrame([{"ticker": ticker, "date": "2024-01-02", "open": 1, "high": 2, "low": 1,
                              "close": 2, "adjusted_close": 2, "volume": 10}])

    monkeypatch.setenv("EODHD_TICKERS", "AAPL.US,TTE.PA")
    monkeypatch.setattr(rest_eodhd, "telecharger_ticker", faux_ticker)
    [(dossier, nom, df)] = rest_eodhd.collecter("2024-01-01")
    assert (dossier, nom) == ("eodhd", "eod")
    assert df["ticker"].tolist() == ["AAPL.US"]
    assert list(df.columns) == rest_eodhd.COLONNES


def test_dolthub_connexion_refusee(monkeypatch):
    reponse = SimpleNamespace(status_code=401)
    http = SimpleNamespace(get=lambda *a, **k: reponse)
    monkeypatch.setenv("DOLTHUB_TOKEN", "jeton-dolthub-secret")
    with pytest.raises(SourceError) as exc:
        db_dolthub.executer("SELECT 1", http)
    assert "accès refusé" in str(exc.value)
    assert "jeton-dolthub-secret" not in str(exc.value)


def test_dolthub_requete_lue_dans_sql_et_parametree():
    modele = db_dolthub.lire_sql("dolthub_ohlcv.sql")
    from datetime import date
    sql = db_dolthub.preparer_sql(modele, "XOM", date(2024, 1, 1), date(2025, 1, 1))
    assert "act_symbol IN ('XOM')" in sql and "'2024-01-02'" in sql
    assert "'2024-01-06'" not in sql  # samedi exclu
    sql = db_dolthub.preparer_sql(modele, ["XOM", "CVX"], date(2024, 1, 1), date(2024, 2, 1))
    assert "act_symbol IN ('XOM', 'CVX')" in sql
    assert "--" not in sql and "SELECT *" not in sql
    with pytest.raises(SourceError):
        db_dolthub.preparer_sql(modele, "XOM' OR '1'='1", date(2024, 1, 1), date(2025, 1, 1))


def test_dolthub_paquets_d_un_mois():
    from datetime import date
    tranches = db_dolthub.paquets(date(2024, 11, 15), date(2025, 2, 10))
    assert tranches == [(date(2024, 11, 15), date(2024, 12, 1)), (date(2024, 12, 1), date(2025, 1, 1)),
                        (date(2025, 1, 1), date(2025, 2, 1)), (date(2025, 2, 1), date(2025, 2, 10))]


# --- Big data : seuil de volume ---------------------------------------------

class FauxClientBigQuery:
    """Imite google.cloud.bigquery.Client : dry run puis exécution."""

    def __init__(self, octets_estimes):
        self.octets_estimes = octets_estimes
        self.configs = []

    def get_table(self, table):
        return SimpleNamespace(num_rows=1_000_000_000, num_bytes=500e9)

    def query(self, sql, job_config):
        self.configs.append(job_config)
        if job_config.dry_run:
            return SimpleNamespace(total_bytes_processed=self.octets_estimes)
        df = pd.DataFrame([{"jour": "2026-11-16", "pays": "FR", "nb_evenements": 10, "nb_mentions": 50,
                            "ton_moyen": -1.5, "goldstein_moyen": 0.3}])
        return SimpleNamespace(to_dataframe=lambda: df)


def test_bigquery_refuse_au_dela_du_seuil(monkeypatch):
    monkeypatch.setenv("GDELT_MAX_GO", "5")
    client = FauxClientBigQuery(octets_estimes=250e9)  # 250 Go estimés
    with pytest.raises(SourceError, match="refusée"):
        bigdata_gdelt.collecter(jours=30, client=client)
    assert len(client.configs) == 1  # seul le dry run a été lancé, pas la requête


def test_bigquery_sous_le_seuil_avec_plafond_de_facturation(monkeypatch):
    monkeypatch.setenv("GDELT_MAX_GO", "5")
    client = FauxClientBigQuery(octets_estimes=0.8e9)
    [(dossier, nom, df)] = bigdata_gdelt.collecter(jours=30, client=client)
    assert (dossier, nom) == ("gdelt", "sentiment")
    assert list(df.columns) == bigdata_gdelt.COLONNES
    assert client.configs[1].maximum_bytes_billed == 5_000_000_000


def test_gdelt_requete_partitionnee_sans_select_etoile():
    texte = bigdata_gdelt.lire_sql("gdelt_sentiment_quotidien.sql")
    sql = "\n".join(l for l in texte.splitlines() if not l.strip().startswith("--"))
    assert "_PARTITIONTIME" in sql and "GROUP BY" in sql
    assert "SELECT *" not in sql and "Actor1Name" not in sql and "LIMIT" not in sql


def test_gdelt_filtre_de_partition_en_litteral_constant():
    from datetime import date, datetime
    modele = bigdata_gdelt.lire_sql("gdelt_sentiment_quotidien.sql")
    sql = bigdata_gdelt.preparer_sql(modele, date(2026, 10, 18))
    # constante : pas de paramètre ni de fonction sur une valeur variable
    assert "_PARTITIONTIME >= TIMESTAMP('2026-10-18')" in sql
    assert "SQLDATE >= 20261018" in sql
    assert "@debut" not in sql and "{" not in sql
    # seul un objet date est accepté : un texte libre est refusé
    for invalide in ["2026-10-18') OR TRUE --", "2026-10-18", datetime(2026, 10, 18)]:
        with pytest.raises(SourceError):
            bigdata_gdelt.preparer_sql(modele, invalide)


def test_mesure_compare_avec_et_sans_filtre_de_partition():
    from datetime import date
    import tools.mesurer_requetes as mesure
    versions = mesure.requetes_gdelt(date(2026, 10, 18))
    c = versions["C. Colonnes utiles et agrégation, sans filtre de partition"]
    d = versions["D. Requête optimisée (sql/gdelt_sentiment_quotidien.sql)"]
    assert "_PARTITIONTIME" in d and "_PARTITIONTIME" not in c
    assert c == d.replace("WHERE _PARTITIONTIME >= TIMESTAMP('2026-10-18')\n  AND ", "WHERE ")
