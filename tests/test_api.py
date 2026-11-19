"""Tests de l'API REST (C5) : authentification, autorisation, données, pagination, erreurs.

Deux familles :
- sans base : documentation OpenAPI, outil de clés, base non configurée ;
- avec base : sur une vraie base PostgreSQL DÉDIÉE AUX TESTS, dont le nom contient
  « test ». La fixture applique db/schema.sql, VIDE les tables de données, insère
  ses propres lignes, puis interroge l'API avec le rôle api_lecture.

    TEST_DATABASE_URL=postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux_test
    python -m pytest tests/test_api.py

Sans TEST_DATABASE_URL, les tests avec base sont ignorés (skip).
TEST_DATABASE_URL_API (facultatif) : connexion api_lecture avec son mot de passe ;
par défaut, la même URL avec l'utilisateur api_lecture.
"""
import json
import os
import secrets
import tempfile
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

# Journal d'accès des tests dans un dossier temporaire (lu par api.config à l'import)
os.environ["API_DOSSIER_LOGS"] = tempfile.mkdtemp(prefix="api_logs_")

from fastapi.testclient import TestClient  # noqa: E402

from api import journal, securite  # noqa: E402
from api.exporter_openapi import FICHIER as FICHIER_OPENAPI, document  # noqa: E402
from api.main import app  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
CLE_LECTEUR = "pfe_" + secrets.token_urlsafe(32)
CLE_ADMIN = "pfe_" + secrets.token_urlsafe(32)
LECTEUR = {"X-API-Key": CLE_LECTEUR}
ADMIN = {"X-API-Key": CLE_ADMIN}

DONNEES_TEST = """
TRUNCATE trade_simule, signal, modele, rejet_chargement, execution_chargement,
         sentiment_quotidien, observation_indicateur, cours_quotidien,
         composition_indice, actif RESTART IDENTITY CASCADE;

INSERT INTO actif (symbole, code_place, nom, type_actif, code_marche, code_secteur) VALUES
    ('TTE',  'PA', 'TotalEnergies', 'ACTION', 'ENERGIE', 10),
    ('XOM',  'US', 'Exxon Mobil',   'ACTION', 'ENERGIE', 10),
    ('AAPL', 'US', 'Apple',         'ACTION', 'US',      45),
    ('MC',   'PA', 'LVMH',          'ACTION', 'EU',      25);

INSERT INTO composition_indice (code_indice, id_actif, date_debut)
SELECT i, a.id_actif, DATE '2024-01-01'
FROM (VALUES ('CAC40', 'TTE.PA'), ('CAC40', 'MC.PA'), ('SX5E', 'TTE.PA'),
             ('SP500', 'XOM.US'), ('SP500', 'AAPL.US')) v(i, t)
JOIN actif a ON a.ticker = v.t;

INSERT INTO cours_quotidien (id_actif, jour, code_source, ouverture, plus_haut, plus_bas,
                             cloture, cloture_ajustee, volume)
SELECT a.id_actif, v.jour::date, v.src, v.o, v.h, v.b, v.c, v.adj, v.vol
FROM (VALUES
    ('AAPL.US', '2026-11-12', 'eodhd',   228.10, 230.00, 227.50, 229.40, 229.40, 41000000),
    ('AAPL.US', '2026-11-12', 'dolthub', 228.10, 230.00, 227.50, 229.90, NULL,   41000000),
    ('AAPL.US', '2026-11-13', 'dolthub', 229.50, 231.20, 228.90, 230.80, NULL,   39000000),
    ('AAPL.US', '2026-11-16', 'eodhd',   230.90, 232.00, 229.80, 231.50, 231.50, 37000000),
    ('XOM.US',  '2026-11-13', 'eodhd',   117.00, 118.00, 116.50, 117.40, 117.40, 15000000),
    ('XOM.US',  '2026-11-16', 'eodhd',   117.30, 118.45, 116.90, 118.02, 118.02, 15230400),
    ('TTE.PA',  '2026-11-13', 'eodhd',    57.90,  58.70,  57.60,  58.30,  58.30,  4000000),
    ('TTE.PA',  '2026-11-16', 'eodhd',    58.12,  58.94,  57.80,  58.61,  58.61,  4123500)
) v(t, jour, src, o, h, b, c, adj, vol)
JOIN actif a ON a.ticker = v.t;

INSERT INTO observation_indicateur (code_indicateur, date_observation, valeur) VALUES
    ('VIX', '2026-11-12', 15.80), ('VIX', '2026-11-13', 16.21),
    ('WTI', '2026-11-12', 70.90), ('WTI', '2026-11-13', 71.42),
    ('HICP_ZE', '2026-09-01', 2.1);

INSERT INTO sentiment_quotidien (code_pays, jour, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen)
VALUES ('US', '2026-11-12', 98000, 700000, -2.91, 0.29),
       ('US', '2026-11-15', 98211, 702133, -2.9134, 0.287),
       ('FR', '2026-11-12', 18000, 120000, -2.40, 0.40),
       ('FR', '2026-11-15', 18342, 121904, -2.4183, 0.412);

INSERT INTO execution_chargement (etape, code_source, fichier_brut, debut, fin, statut,
                                  lignes_lues, lignes_ecrites, lignes_deja_presentes)
VALUES ('eodhd', 'eodhd', 'data/raw/eodhd/20261117T061002_eod.csv',
        '2026-11-17 06:10:05+01', '2026-11-17 06:10:09+01', 'SUCCES', 10, 6, 2);
INSERT INTO rejet_chargement (id_execution, code_motif, nb_lignes) VALUES (1, 'INCOHERENCE_OHLC', 2);

INSERT INTO modele (nom, version, code_marche, debut_apprentissage, fin_apprentissage)
VALUES ('xgb_energie', '1.0', 'ENERGIE', '2021-01-04', '2025-12-31');
INSERT INTO signal (id_modele, id_actif, jour, decision, probabilite_hausse, explication, resume_explication)
SELECT 1, id_actif, '2026-11-16', 'ACHAT', 0.6412, '{"petrole_brent": 0.21, "vix": -0.03}',
       'Hausse du Brent et ton de l''actualité en amélioration.'
FROM actif WHERE ticker = 'TTE.PA';
INSERT INTO trade_simule (id_signal, sens, date_entree, prix_entree, quantite)
VALUES (1, 'LONG', '2026-11-17', 58.70, 100);

REFRESH MATERIALIZED VIEW dataset_quotidien;
"""


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def cles(monkeypatch):
    """Deux clés de test (une par profil) ; seules leurs empreintes sont dans l'environnement."""
    monkeypatch.setenv("API_CLES_LECTEUR", f"test-lecteur:{securite.empreinte(CLE_LECTEUR)}")
    monkeypatch.setenv("API_CLES_ADMIN", f"test-admin:{securite.empreinte(CLE_ADMIN)}")
    monkeypatch.setenv("API_LIMITE_PAR_MINUTE", "1000")
    securite.reinitialiser_debit()
    yield
    securite.reinitialiser_debit()


@pytest.fixture(scope="module")
def url_api():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL non définie : tests avec base ignorés")
    if "test" not in (conninfo_to_dict(url).get("dbname") or ""):
        pytest.skip("TEST_DATABASE_URL doit désigner une base dédiée dont le nom contient « test »")

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute((RACINE / "db" / "schema.sql").read_text(encoding="utf-8"))
        conn.execute(DONNEES_TEST)

    url_lecture = os.getenv("TEST_DATABASE_URL_API")
    if not url_lecture:
        parametres = conninfo_to_dict(url)
        parametres.pop("password", None)
        parametres["user"] = "api_lecture"
        url_lecture = make_conninfo(**parametres)

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL_API", url_lecture)
        yield url_lecture


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def api(url_api, client):
    """Client de test branché sur la base de test."""
    return client


# ---------------------------------------------------------------------------
# Sans base : documentation OpenAPI et outils
# ---------------------------------------------------------------------------
def test_openapi_securite_declaree_et_appliquee():
    doc = app.openapi()
    assert doc["components"]["securitySchemes"]["CleAPI"] == {
        "type": "apiKey", "in": "header", "name": "X-API-Key",
        "description": doc["components"]["securitySchemes"]["CleAPI"]["description"]}
    for chemin, operations in doc["paths"].items():
        for operation in operations.values():
            assert operation["summary"] and operation["description"], chemin
            assert "example" in operation["responses"]["200"]["content"]["application/json"], chemin
            assert "429" in operation["responses"], chemin
            if chemin == "/sante":
                assert "security" not in operation
                continue
            assert operation["security"] == [{"CleAPI": []}], chemin
            assert "401" in operation["responses"], chemin
            if chemin.startswith(("/chargements", "/controles")):
                assert "403" in operation["responses"], chemin


def test_openapi_parametres_decrits():
    for chemin, operations in app.openapi()["paths"].items():
        for operation in operations.values():
            for parametre in operation.get("parameters", []):
                assert parametre.get("description"), f"{chemin} : {parametre['name']}"


def test_openapi_exporte_a_jour():
    assert FICHIER_OPENAPI.exists(), "lancer : python -m api.exporter_openapi"
    assert json.loads(FICHIER_OPENAPI.read_text(encoding="utf-8")) == json.loads(document()), \
        "docs/openapi.json n'est pas à jour : python -m api.exporter_openapi"


def test_documentation_publique_sans_donnees(client):
    """/docs, /redoc et /openapi.json sont publics par choix : ils ne décrivent que le contrat."""
    for route in ["/docs", "/redoc", "/openapi.json"]:
        assert client.get(route).status_code == 200
    # une route de données reste fermée sans clé
    assert client.get("/actifs").status_code == 401


def test_empreinte_et_identification():
    assert securite.empreinte("abc") == \
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert securite.identifier(CLE_LECTEUR).role == "lecteur"
    assert securite.identifier(CLE_ADMIN).nom == "test-admin"
    assert securite.identifier("pfe_mauvaise") is None


def test_entree_mal_formee_ignoree(monkeypatch):
    monkeypatch.setenv("API_CLES_LECTEUR", "sans-empreinte,nom:pas_hexa")
    assert securite.cles_configurees() == [(securite.empreinte(CLE_ADMIN), "admin", "test-admin")]


def test_ip_tronquee():
    assert journal.ip_tronquee("203.0.113.42") == "203.0.113.0"
    assert journal.ip_tronquee("2001:db8:85a3:8d3:1319:8a2e:370:7348") == "2001:db8:85a3::"
    assert journal.ip_tronquee("testclient") == "inconnue"


def test_base_non_configuree_503(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL_API", raising=False)
    r = client.get("/marches", headers=LECTEUR)
    assert r.status_code == 503
    assert r.json() == {"detail": "Base de données indisponible. Réessayer plus tard."}
    assert client.get("/sante").json()["base"] == "non_configuree"


def test_401_avant_tout_acces_base(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL_API", raising=False)
    assert client.get("/dataset").status_code == 401


# ---------------------------------------------------------------------------
# Authentification et autorisation
# ---------------------------------------------------------------------------
def test_sante_publique(api):
    r = api.get("/sante")
    assert r.status_code == 200
    assert r.json()["base"] == "joignable"
    assert r.json()["dernier_jour_dataset"] == "2026-11-16"


def test_401_sans_cle(api):
    r = api.get("/actifs")
    assert r.status_code == 401
    assert r.json() == {"detail": "Clé d'API absente : en-tête X-API-Key requis."}
    assert r.headers["WWW-Authenticate"] == "ApiKey"


def test_401_cle_fausse(api):
    r = api.get("/actifs", headers={"X-API-Key": "pfe_cle_inventee"})
    assert r.status_code == 401
    assert r.json() == {"detail": "Clé d'API invalide."}


@pytest.mark.parametrize("route", ["/chargements", "/controles/ecarts-sources"])
def test_403_lecteur_sur_route_admin(api, route):
    r = api.get(route, headers=LECTEUR)
    assert r.status_code == 403
    assert "admin" in r.json()["detail"]


def test_moi(api):
    assert api.get("/moi", headers=LECTEUR).json() == \
        {"profil": "lecteur", "nom_cle": "test-lecteur", "routes_admin": False}
    assert api.get("/moi", headers=ADMIN).json()["profil"] == "admin"


def test_admin_a_aussi_les_droits_lecteur(api):
    assert api.get("/actifs", headers=ADMIN).status_code == 200


def test_routes_admin(api):
    r = api.get("/chargements", headers=ADMIN)
    assert r.status_code == 200
    chargement = r.json()["elements"][0]
    assert chargement["lignes_deja_presentes"] == 2
    assert chargement["rejets"][0]["motif"] == "INCOHERENCE_OHLC"

    ecarts = api.get("/controles/ecarts-sources", headers=ADMIN).json()
    assert ecarts["total"] == 1
    assert ecarts["elements"][0]["ticker"] == "AAPL.US"
    assert ecarts["elements"][0]["source_1"] == "dolthub"


# ---------------------------------------------------------------------------
# Données (200)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("route, total", [("/marches", 3), ("/places", 7), ("/secteurs", 11),
                                          ("/indices", 3), ("/pays", 7), ("/indicateurs", 6)])
def test_referentiels(api, route, total):
    r = api.get(route, headers=LECTEUR)
    assert r.status_code == 200
    assert r.json()["total"] == total


def test_actifs_et_filtres(api):
    tous = api.get("/actifs", headers=LECTEUR).json()
    assert tous["total"] == 4
    assert "id_actif" not in tous["elements"][0]  # pas d'identifiant interne exposé

    def tickers(params):
        return [a["ticker"] for a in api.get("/actifs", params=params, headers=LECTEUR).json()["elements"]]

    assert tickers({"marche": "ENERGIE"}) == ["TTE.PA", "XOM.US"]
    assert tickers({"indice": "CAC40"}) == ["MC.PA", "TTE.PA"]
    assert tickers({"secteur": 45}) == ["AAPL.US"]
    assert tickers({"place": "PA", "secteur": 10}) == ["TTE.PA"]


def test_un_actif(api):
    r = api.get("/actifs/TTE.PA", headers=LECTEUR)
    assert r.status_code == 200
    assert r.json()["indices"] == ["CAC40", "SX5E"]
    assert r.json()["secteur"] == "Énergie"


def test_cours_consolides(api):
    r = api.get("/actifs/AAPL.US/cours", headers=LECTEUR)
    assert r.status_code == 200
    jours = r.json()["elements"]
    assert [c["jour"] for c in jours] == ["2026-11-12", "2026-11-13", "2026-11-16"]
    assert jours[0]["source"] == "eodhd"  # RG11 : EODHD prioritaire sur DoltHub
    assert jours[0]["cloture"] == 229.4
    filtre = api.get("/actifs/AAPL.US/cours", params={"debut": "2026-11-13", "fin": "2026-11-13"},
                     headers=LECTEUR).json()
    assert filtre["total"] == 1


def test_observations_et_sentiment(api):
    obs = api.get("/indicateurs/WTI/observations", headers=LECTEUR).json()
    assert obs["elements"][-1] == {"date_observation": "2026-11-13", "valeur": 71.42,
                                   "date_disponibilite": "2026-11-14"}
    fr = api.get("/sentiment", params={"pays": "FR", "debut": "2026-11-14"}, headers=LECTEUR).json()
    assert fr["total"] == 1 and fr["elements"][0]["nb_evenements"] == 18342


def test_dataset(api):
    r = api.get("/dataset", params={"jour": "2026-11-16", "marche": "ENERGIE"}, headers=LECTEUR)
    assert r.status_code == 200
    lignes = r.json()["elements"]
    assert [l["ticker"] for l in lignes] == ["TTE.PA", "XOM.US"]
    xom = lignes[1]
    assert "id_actif" not in xom
    assert xom["vix"] == 16.21                     # disponible le 14/11, utilisée le 16/11
    assert xom["sentiment_jour"] == "2026-11-15"   # veille, pays de la place (US)
    assert api.get("/dataset", params={"ticker": "AAPL.US"}, headers=LECTEUR).json()["total"] == 3


def test_signaux_et_trades(api):
    signaux = api.get("/signaux", params={"decision": "ACHAT"}, headers=LECTEUR).json()
    assert signaux["total"] == 1
    assert signaux["elements"][0]["modele"] == "xgb_energie"
    assert "id_modele" not in signaux["elements"][0]
    trades = api.get("/trades", params={"ouvert": True}, headers=LECTEUR).json()
    assert trades["elements"][0]["rendement"] is None
    assert api.get("/trades", params={"ouvert": False}, headers=LECTEUR).json()["total"] == 0


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------
def test_pagination(api):
    page1 = api.get("/actifs", params={"limit": 3}, headers=LECTEUR).json()
    assert (page1["total"], page1["limit"], page1["offset"], page1["offset_suivant"]) == (4, 3, 0, 3)
    assert len(page1["elements"]) == 3
    page2 = api.get("/actifs", params={"limit": 3, "offset": 3}, headers=LECTEUR).json()
    assert len(page2["elements"]) == 1 and page2["offset_suivant"] is None


@pytest.mark.parametrize("params", [{"limit": 1001}, {"limit": 0}, {"offset": -1}])
def test_pagination_bornee(api, params):
    assert api.get("/dataset", params=params, headers=LECTEUR).status_code == 422


def test_limit_par_defaut(api):
    assert api.get("/dataset", headers=LECTEUR).json()["limit"] == 100


# ---------------------------------------------------------------------------
# Erreurs : 404, 422, 400, 429, 500
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("route", ["/actifs/ZZZ.US", "/actifs/ZZZ.US/cours"])
def test_404_ticker_inconnu(api, route):
    r = api.get(route, headers=LECTEUR)
    assert r.status_code == 404
    assert r.json() == {"detail": "Actif introuvable : ZZZ.US."}


def test_404_indicateur_inconnu(api):
    assert api.get("/indicateurs/PETROLE/observations", headers=LECTEUR).status_code == 404


@pytest.mark.parametrize("route, params", [
    ("/actifs/AAPL.US/cours", {"debut": "2026-13-01"}),
    ("/dataset", {"jour": "16/11/2026"}),
    ("/sentiment", {"fin": "hier"}),
])
def test_422_date_invalide(api, route, params):
    r = api.get(route, params=params, headers=LECTEUR)
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][0] == "query"


@pytest.mark.parametrize("route, params", [
    ("/actifs", {"marche": "US' OR '1'='1"}),
    ("/dataset", {"ticker": "AAPL.US'; DROP TABLE actif; --"}),
])
def test_422_injection_refusee(api, route, params):
    assert api.get(route, params=params, headers=LECTEUR).status_code == 422


def test_400_filtres_incoherents(api):
    r = api.get("/dataset", params={"debut": "2026-11-16", "fin": "2026-11-01"}, headers=LECTEUR)
    assert r.status_code == 400 and "Période invalide" in r.json()["detail"]
    r = api.get("/actifs", params={"marche": "XX"}, headers=LECTEUR)
    assert r.status_code == 400
    assert r.json()["detail"] == "Marché inconnu : XX. Valeurs possibles : ENERGIE, EU, US."


def test_429_limite_de_debit(api, monkeypatch):
    monkeypatch.setenv("API_LIMITE_PAR_MINUTE", "3")
    codes = [api.get("/marches", headers=LECTEUR).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    r = api.get("/marches", headers=LECTEUR)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    # la limite est par clé : l'admin n'est pas bloqué par le lecteur
    assert api.get("/marches", headers=ADMIN).status_code == 200


def test_429_essais_de_cles(api, monkeypatch):
    monkeypatch.setenv("API_LIMITE_PAR_MINUTE", "2")
    codes = [api.get("/actifs", headers={"X-API-Key": f"essai{i}"}).status_code for i in range(3)]
    assert codes == [401, 401, 429]


def test_500_sans_pile(api, monkeypatch):
    from api.routes import referentiels

    def panne(*args, **kwargs):
        raise ZeroDivisionError("bug imprévu")

    monkeypatch.setattr(referentiels, "lire_page", panne)
    r = api.get("/marches", headers=LECTEUR)
    assert r.status_code == 500
    assert r.json() == {"detail": "Erreur interne du serveur."}
    assert "Traceback" not in r.text and "ZeroDivision" not in r.text


# ---------------------------------------------------------------------------
# Sécurité de la connexion, en-têtes, journal
# ---------------------------------------------------------------------------
def test_connexion_api_en_lecture_seule(url_api):
    from api import base
    with base.ouvrir() as conn:
        assert base.lire(conn, "SHOW default_transaction_read_only")[0]["default_transaction_read_only"] == "on"
        assert base.lire(conn, "SELECT current_user AS u")[0]["u"] == "api_lecture"
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("DELETE FROM actif")


def test_entetes_de_securite_et_cors(api):
    r = api.get("/actifs", headers={**LECTEUR, "Origin": "https://site-inconnu.example"})
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"
    assert "access-control-allow-origin" not in r.headers  # CORS fermé par défaut


def test_journal_acces(api):
    api.get("/actifs/TTE.PA", params={"x": "1"}, headers=LECTEUR)
    api.get("/chargements", headers=LECTEUR)
    for h in journal.obtenir_journal().handlers:
        h.flush()
    contenu = journal.FICHIER.read_text(encoding="utf-8")
    assert "GET /actifs/TTE.PA 200" in contenu and "profil=lecteur cle=test-lecteur" in contenu
    assert "GET /chargements 403" in contenu
    assert "ip=inconnue" in contenu
    assert CLE_LECTEUR not in contenu and CLE_ADMIN not in contenu  # jamais la clé
    assert "x=1" not in contenu  # ni les paramètres de requête
