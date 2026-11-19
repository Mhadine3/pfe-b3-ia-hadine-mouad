"""Tests de l'import dans PostgreSQL (aggregate.py, aggregation/chargement.py).

Ils ont besoin d'un serveur PostgreSQL : TEST_DATABASE_URL (ou, à défaut,
DATABASE_URL). Le test ne touche PAS à cette base : il crée une base
temporaire pfe_test_<aléatoire> sur le même serveur et la supprime à la fin
(droit CREATEDB nécessaire). Sans serveur, les tests sont ignorés (skip).

    TEST_DATABASE_URL=postgresql://postgres:motdepasse@localhost:5432/postgres python -m pytest tests/test_chargement.py
"""
import os
import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
from psycopg.conninfo import make_conninfo  # noqa: E402

import aggregate  # noqa: E402
from aggregation import referentiels as ref  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "raw"
URL_SERVEUR = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")


@contextmanager
def base_temporaire():
    """Crée une base vide sur le serveur de test, la supprime à la fin."""
    if not URL_SERVEUR:
        pytest.skip("TEST_DATABASE_URL / DATABASE_URL non défini : tests de chargement ignorés")
    nom = f"pfe_test_{uuid.uuid4().hex[:8]}"
    try:
        admin = psycopg.connect(URL_SERVEUR, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        pytest.skip(f"serveur PostgreSQL injoignable : {str(exc).splitlines()[0]}")
    try:
        admin.execute(f'CREATE DATABASE "{nom}"')
    except psycopg.Error as exc:
        admin.close()
        pytest.skip(f"création d'une base de test impossible : {exc}")
    try:
        yield make_conninfo(URL_SERVEUR, dbname=nom)
    finally:
        admin.execute(f'DROP DATABASE IF EXISTS "{nom}" WITH (FORCE)')
        admin.close()


def lancer(monkeypatch, tmp_path, url, raw=FIXTURES, etapes=()):
    """Lance aggregate.py comme en ligne de commande, journal et fichiers dans tmp_path."""
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("RAW_DIR", str(raw))
    monkeypatch.setenv("ETAPES_DIR", str(tmp_path / "etapes"))
    monkeypatch.setattr(aggregate, "DOSSIER_LOGS", tmp_path / "logs")
    return aggregate.main(list(etapes))


def compter(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


CLES = {  # clé naturelle de chaque table de faits (contraintes UNIQUE du schéma)
    "actif": "symbole, code_place",
    "cours_quotidien": "id_actif, jour, code_source",
    "observation_indicateur": "code_indicateur, date_observation",
    "sentiment_quotidien": "code_pays, jour",
    "composition_indice": "code_indice, id_actif, date_debut",
    "dataset_quotidien": "id_actif, jour",
}


@pytest.fixture(scope="module")
def base_chargee_deux_fois(tmp_path_factory):
    """Charge les fixtures deux fois de suite ; garde les comptes après chaque passage."""
    monkeypatch = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("chargement")
    with base_temporaire() as url:
        codes, comptes = [], []
        for _ in range(2):
            codes.append(lancer(monkeypatch, tmp, url))
            with psycopg.connect(url) as conn:
                comptes.append({t: compter(conn, t) for t in CLES})
        with psycopg.connect(url) as conn:
            yield conn, codes, comptes
    monkeypatch.undo()


def test_deux_imports_reussissent(base_chargee_deux_fois):
    _, codes, _ = base_chargee_deux_fois
    assert codes == [0, 0]


def test_relance_n_ajoute_aucune_ligne(base_chargee_deux_fois):
    _, _, (premier, second) = base_chargee_deux_fois
    assert premier == second
    assert premier["cours_quotidien"] == 36 and premier["actif"] == 15


def test_aucun_doublon_sur_les_cles_naturelles(base_chargee_deux_fois):
    conn, _, _ = base_chargee_deux_fois
    for table, cle in CLES.items():
        doublons = conn.execute(
            f"SELECT count(*) FROM (SELECT {cle} FROM {table} GROUP BY {cle} HAVING count(*) > 1) d"
        ).fetchone()[0]
        assert doublons == 0, table


def test_journal_second_passage_tout_deja_present(base_chargee_deux_fois):
    conn, _, _ = base_chargee_deux_fois
    lignes = conn.execute("""
        SELECT code_source, statut, lignes_ecrites, lignes_deja_presentes
          FROM execution_chargement
         WHERE etape <> 'dataset'  -- second passage : après le premier calcul du dataset
           AND id_execution > (SELECT min(id_execution) FROM execution_chargement WHERE etape = 'dataset')
    """).fetchall()
    assert len(lignes) == 6
    for source, statut, ecrites, deja in lignes:
        assert (statut, ecrites) == ("SUCCES", 0), source
        assert deja > 0, source


def test_rejets_par_motif_dans_la_base(base_chargee_deux_fois):
    conn, _, _ = base_chargee_deux_fois
    rejets = dict(conn.execute("""
        SELECT r.code_motif, r.nb_lignes FROM rejet_chargement r
          JOIN execution_chargement e USING (id_execution)
         WHERE e.id_execution = (SELECT min(id_execution) FROM execution_chargement
                                  WHERE code_source = 'eodhd')""").fetchall())
    assert rejets == {"DOUBLON": 2, "LIGNE_CORROMPUE": 1, "VALEUR_MANQUANTE": 1, "HORS_DOMAINE": 1,
                      "INCOHERENCE_OHLC": 1, "DATE_INVALIDE": 1, "HORS_PERIMETRE": 1, "ACTIF_INCONNU": 1}


def test_dataset_quotidien_rempli(base_chargee_deux_fois):
    conn, _, comptes = base_chargee_deux_fois
    assert comptes[1]["dataset_quotidien"] > 0
    total, avec_vix, avec_inflation, avec_ton = conn.execute("""
        SELECT count(*), count(vix), count(inflation_zone_euro), count(ton_moyen)
          FROM dataset_quotidien""").fetchone()
    assert total == comptes[1]["dataset_quotidien"]
    assert avec_vix == total and avec_inflation == total and avec_ton > 0
    # RG11 : AAPL est fourni par EODHD et DoltHub, EODHD (priorité 1) l'emporte
    sources = {s for (s,) in conn.execute(
        "SELECT DISTINCT source_cours FROM dataset_quotidien WHERE ticker = 'AAPL.US'")}
    assert sources == {"eodhd"}
    # BRK.B (DoltHub) relié à BRK-B.US de l'univers Wikipedia
    assert conn.execute("SELECT count(*) FROM dataset_quotidien WHERE ticker = 'BRK-B.US'").fetchone()[0] == 3


def test_referentiels_python_identiques_a_la_base(base_chargee_deux_fois):
    conn, _, _ = base_chargee_deux_fois
    assert dict(conn.execute("SELECT code_fips, code_pays FROM pays").fetchall()) == ref.FIPS_VERS_ISO
    places = {p for (p,) in conn.execute("SELECT code_place FROM place_cotation")}
    assert set(ref.SUFFIXE_VERS_PLACE.values()) == places == ref.PLACES_US | ref.PLACES_ZONE_EURO
    assert {c for (c,) in conn.execute("SELECT code_secteur FROM secteur")} == set(ref.SECTEURS)
    assert {c for (c,) in conn.execute("SELECT code_indice FROM indice")} == set(ref.INDICES.values())
    series = dict(conn.execute("SELECT code_serie, code_indicateur FROM indicateur WHERE code_source = 'fred'"))
    assert series == {k: v for k, v in ref.SERIES_INDICATEURS.items() if k != "hicp"}
    motifs = {m for (m,) in conn.execute("SELECT code_motif FROM motif_rejet")}
    assert motifs >= {"DOUBLON", "LIGNE_CORROMPUE", "DATE_INVALIDE", "VALEUR_MANQUANTE", "HORS_DOMAINE",
                      "INCOHERENCE_OHLC", "ACTIF_INCONNU", "HORS_PERIMETRE"}


def test_fichier_plus_recent_met_a_jour_et_historise(monkeypatch, tmp_path):
    """Nouvelle collecte : un cours révisé est mis à jour (pas dupliqué), une sortie d'indice est close."""
    raw = tmp_path / "raw"
    shutil.copytree(FIXTURES, raw)
    with base_temporaire() as url:
        assert lancer(monkeypatch, tmp_path, url, raw) == 0

        # Collecte du lendemain : KO sort du S&P 500, clôture ajustée d'AAPL révisée (dividende)
        wiki = (raw / "wikipedia" / "20261116T080000_composition.csv").read_text(encoding="utf-8")
        (raw / "wikipedia" / "20261117T080000_composition.csv").write_text(
            wiki.replace("S&P 500,KO,Coca-Cola,Consumer Staples\n", ""), encoding="utf-8")
        eod = (raw / "eodhd" / "20261116T080000_eod.csv").read_text(encoding="utf-8")
        (raw / "eodhd" / "20261117T080000_eod.csv").write_text(
            eod.replace("AAPL.US,2026-11-09,227.5,230.1,226.8,229.4,229.4,",
                        "AAPL.US,2026-11-09,227.5,230.1,226.8,229.4,229.1,"), encoding="utf-8")

        with psycopg.connect(url) as conn:
            avant = compter(conn, "cours_quotidien")
        assert lancer(monkeypatch, tmp_path, url, raw, ["univers", "eodhd", "dataset"]) == 0

        with psycopg.connect(url) as conn:
            assert compter(conn, "cours_quotidien") == avant
            ajustee = conn.execute("""SELECT c.cloture_ajustee FROM cours_quotidien c JOIN actif a USING (id_actif)
                                       WHERE a.ticker = 'AAPL.US' AND c.jour = '2026-11-09'
                                         AND c.code_source = 'eodhd'""").fetchone()[0]
            assert float(ajustee) == 229.1
            ecrites, deja = conn.execute("""SELECT lignes_ecrites, lignes_deja_presentes FROM execution_chargement
                                             WHERE code_source = 'eodhd' ORDER BY id_execution DESC LIMIT 1""").fetchone()
            assert (ecrites, deja) == (1, 20)
            periodes = conn.execute("""SELECT c.code_indice, c.date_debut::text, c.date_fin::text
                                         FROM composition_indice c JOIN actif a USING (id_actif)
                                        WHERE a.ticker = 'KO.US'""").fetchall()
            assert periodes == [("SP500", "2026-11-16", "2026-11-17")]  # close, pas supprimée
