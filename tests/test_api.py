"""Tests de l'API sur une vraie base déjà chargée (DATABASE_URL) ; ignorés sinon."""
import psycopg
import pytest
from fastapi.testclient import TestClient

from api.main import app
from sources.common import env


def _base_disponible() -> bool:
    url = env("DATABASE_URL")
    if not url:
        return False
    try:
        with psycopg.connect(url, connect_timeout=3) as conn:
            return conn.execute("SELECT COUNT(*) FROM actif").fetchone()[0] > 0
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(not _base_disponible(), reason="base de test indisponible")
client = TestClient(app)


def test_sante():
    r = client.get("/sante")
    assert r.status_code == 200 and r.json()["statut"] == "ok"
    assert r.json()["nb_actifs"] > 0


def test_marches_et_filtre_actifs():
    marches = {m["code"] for m in client.get("/marches").json()}
    assert marches == {"US", "FR_EU", "ENERGIE"}
    energie = client.get("/actifs", params={"marche": "ENERGIE", "limite": 1000}).json()
    assert energie and all(a["marche"] == "ENERGIE" for a in energie)


def test_filtre_indice():
    assert len(client.get("/actifs", params={"indice": "CAC40", "limite": 1000}).json()) == 40


def test_fiche_actif_insensible_a_la_casse():
    r = client.get("/actifs/tte.pa")
    assert r.status_code == 200
    assert r.json()["indices"] == ["CAC40", "ESTX50"]


def test_cours_tries_du_plus_recent_au_plus_ancien():
    cours = client.get("/actifs/XOM.US/cours", params={"limite": 5}).json()
    assert len(cours) == 5
    dates = [c["date_cours"] for c in cours]
    assert dates == sorted(dates, reverse=True)
    assert all(c["source"] == "dolthub" for c in cours)


def test_observations_indicateur():
    r = client.get("/indicateurs/vix/observations", params={"limite": 3})
    assert r.status_code == 200 and len(r.json()) == 3


@pytest.mark.parametrize("url", ["/actifs/INCONNU.US", "/actifs/INCONNU.US/cours",
                                 "/indicateurs/inconnu/observations"])
def test_ressource_inconnue_404(url):
    assert client.get(url).status_code == 404


@pytest.mark.parametrize("params", [{"limite": 0}, {"limite": 1001}, {"decalage": -1}])
def test_pagination_invalide_422(params):
    assert client.get("/actifs", params=params).status_code == 422


def test_date_invalide_422():
    assert client.get("/sentiment", params={"debut": "hier"}).status_code == 422


def test_injection_sql_sans_effet():
    r = client.get("/actifs", params={"marche": "US'; DROP TABLE actif;--"})
    assert r.status_code == 200 and r.json() == []
    assert client.get("/sante").json()["nb_actifs"] > 0


def test_connexion_en_lecture_seule():
    from api.main import base

    generateur = base()  # référence gardée : sa fermeture fermerait la connexion
    conn = next(generateur)
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("UPDATE actif SET nom = nom")
    generateur.close()
