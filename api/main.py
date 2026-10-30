"""API REST du projet : expose la base PostgreSQL en lecture seule.

Lancement : uvicorn api.main:app --reload
Documentation interactive : http://127.0.0.1:8000/docs
"""
from datetime import date
from typing import Annotated, Iterator

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from psycopg.rows import dict_row

from sources.common import env

LIMITE_DEFAUT = 100
LIMITE_MAX = 1000

app = FastAPI(
    title="Signaux de trading explicables",
    description="Actifs, cours, macroéconomie, sentiment et signaux. Lecture seule ; "
    "les signaux et trades sont simulés et ne constituent pas un conseil en investissement.",
    version="0.1.0",
)


def base() -> Iterator[psycopg.Connection]:
    url = env("DATABASE_URL")
    if not url:
        raise HTTPException(503, "DATABASE_URL absent : le renseigner dans .env")
    try:
        # Imposé au serveur : en autocommit, conn.read_only serait ignoré par psycopg.
        # PostgreSQL refuse ainsi toute écriture, même en cas de bug dans une route.
        conn = psycopg.connect(
            url,
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=5,
            options="-c default_transaction_read_only=on",
        )
    except psycopg.OperationalError:
        raise HTTPException(503, "base de données inaccessible") from None
    with conn:
        yield conn


Base = Annotated[psycopg.Connection, Depends(base)]
Limite = Annotated[int, Query(ge=1, le=LIMITE_MAX)]
Decalage = Annotated[int, Query(ge=0)]


def _un(conn: psycopg.Connection, sql: str, params: dict, message: str) -> dict:
    ligne = conn.execute(sql, params).fetchone()
    if ligne is None:
        raise HTTPException(404, message)
    return ligne


def _actif_existe(conn: psycopg.Connection, ticker: str) -> None:
    _un(conn, "SELECT 1 FROM actif WHERE ticker = %(t)s", {"t": ticker.upper()},
        f"actif inconnu : {ticker}")


@app.get("/sante", tags=["Système"])
def sante(conn: Base) -> dict:
    """Vérifie la base et donne la fraîcheur des données."""
    return conn.execute(
        """
        SELECT 'ok' AS statut,
               (SELECT COUNT(*) FROM actif) AS nb_actifs,
               (SELECT MAX(date_cours) FROM cours_quotidien) AS dernier_cours,
               (SELECT MAX(date_sentiment) FROM sentiment_quotidien) AS dernier_sentiment,
               (SELECT MAX(fin) FROM execution_chargement) AS dernier_chargement
        """
    ).fetchone()


@app.get("/chargements", tags=["Système"])
def chargements(conn: Base, limite: Limite = 20) -> list[dict]:
    """Journal des derniers chargements, avec les rejets par motif."""
    return conn.execute(
        """
        SELECT etape, statut, debut, fin, nb_lus, nb_rejetes, nb_ecrits, rejets, message
        FROM execution_chargement
        ORDER BY execution_id DESC
        LIMIT %(limite)s
        """,
        {"limite": limite},
    ).fetchall()


@app.get("/marches", tags=["Référentiels"])
def marches(conn: Base) -> list[dict]:
    return conn.execute(
        """
        SELECT m.code, m.libelle, COUNT(a.actif_id) AS nb_actifs
        FROM marche m LEFT JOIN actif a USING (marche_id)
        GROUP BY m.marche_id, m.code, m.libelle
        ORDER BY m.marche_id
        """
    ).fetchall()


@app.get("/actifs", tags=["Actifs"])
def actifs(
    conn: Base,
    marche: str | None = None,
    secteur: str | None = None,
    indice: str | None = None,
    limite: Limite = LIMITE_DEFAUT,
    decalage: Decalage = 0,
) -> list[dict]:
    """Liste filtrable : `marche` (US, FR_EU, ENERGIE), `secteur`, `indice` (SP500, CAC40, ESTX50)."""
    return conn.execute(
        """
        SELECT a.ticker, a.nom, a.type_actif, a.bourse, a.devise, a.code_pays,
               s.libelle AS secteur, m.code AS marche
        FROM actif a
        JOIN marche m USING (marche_id)
        LEFT JOIN secteur s USING (secteur_id)
        WHERE (%(marche)s::text IS NULL OR m.code = %(marche)s)
          AND (%(secteur)s::text IS NULL OR s.libelle = %(secteur)s)
          AND (%(indice)s::text IS NULL OR EXISTS (
                SELECT 1 FROM composition_indice ci JOIN indice i USING (indice_id)
                WHERE ci.actif_id = a.actif_id AND i.code = %(indice)s))
        ORDER BY a.ticker
        LIMIT %(limite)s OFFSET %(decalage)s
        """,
        {"marche": marche, "secteur": secteur, "indice": indice,
         "limite": limite, "decalage": decalage},
    ).fetchall()


@app.get("/actifs/{ticker}", tags=["Actifs"])
def actif(ticker: str, conn: Base) -> dict:
    """Fiche d'un actif, au format EODHD : `AAPL.US`, `TTE.PA`, `ADS.XETRA`."""
    return _un(
        conn,
        """
        SELECT a.ticker, a.nom, a.type_actif, a.bourse, a.devise, a.code_pays,
               s.libelle AS secteur, m.code AS marche,
               COALESCE(ARRAY_AGG(i.code ORDER BY i.code) FILTER (WHERE i.code IS NOT NULL), '{}') AS indices
        FROM actif a
        JOIN marche m USING (marche_id)
        LEFT JOIN secteur s USING (secteur_id)
        LEFT JOIN composition_indice ci USING (actif_id)
        LEFT JOIN indice i USING (indice_id)
        WHERE a.ticker = %(ticker)s
        GROUP BY a.actif_id, s.libelle, m.code
        """,
        {"ticker": ticker.upper()},
        f"actif inconnu : {ticker}",
    )


@app.get("/actifs/{ticker}/cours", tags=["Actifs"])
def cours(
    ticker: str,
    conn: Base,
    debut: date | None = None,
    fin: date | None = None,
    limite: Limite = LIMITE_DEFAUT,
) -> list[dict]:
    """Cours consolidés, du plus récent au plus ancien."""
    _actif_existe(conn, ticker)
    return conn.execute(
        """
        SELECT c.date_cours, c.ouverture, c.haut, c.bas, c.cloture, c.cloture_ajustee,
               c.volume_ajuste, s.code AS source
        FROM v_cours_consolide c
        JOIN actif a USING (actif_id)
        JOIN source s USING (source_id)
        WHERE a.ticker = %(ticker)s
          AND (%(debut)s::date IS NULL OR c.date_cours >= %(debut)s)
          AND (%(fin)s::date IS NULL OR c.date_cours <= %(fin)s)
        ORDER BY c.date_cours DESC
        LIMIT %(limite)s
        """,
        {"ticker": ticker.upper(), "debut": debut, "fin": fin, "limite": limite},
    ).fetchall()


@app.get("/indicateurs", tags=["Macroéconomie"])
def indicateurs(conn: Base) -> list[dict]:
    return conn.execute(
        """
        SELECT i.code, i.libelle, i.unite, i.frequence, i.zone, s.code AS source,
               MAX(o.date_observation) AS derniere_observation
        FROM indicateur i
        JOIN source s USING (source_id)
        LEFT JOIN observation_indicateur o USING (indicateur_id)
        GROUP BY i.indicateur_id, s.code
        ORDER BY i.indicateur_id
        """
    ).fetchall()


@app.get("/indicateurs/{code}/observations", tags=["Macroéconomie"])
def observations(
    code: str,
    conn: Base,
    debut: date | None = None,
    fin: date | None = None,
    limite: Limite = LIMITE_DEFAUT,
) -> list[dict]:
    _un(conn, "SELECT 1 FROM indicateur WHERE code = %(c)s", {"c": code},
        f"indicateur inconnu : {code}")
    return conn.execute(
        """
        SELECT o.date_observation, o.valeur
        FROM observation_indicateur o JOIN indicateur i USING (indicateur_id)
        WHERE i.code = %(code)s
          AND (%(debut)s::date IS NULL OR o.date_observation >= %(debut)s)
          AND (%(fin)s::date IS NULL OR o.date_observation <= %(fin)s)
        ORDER BY o.date_observation DESC
        LIMIT %(limite)s
        """,
        {"code": code, "debut": debut, "fin": fin, "limite": limite},
    ).fetchall()


@app.get("/sentiment", tags=["Sentiment"])
def sentiment(
    conn: Base,
    pays: str | None = None,
    debut: date | None = None,
    fin: date | None = None,
    limite: Limite = LIMITE_DEFAUT,
) -> list[dict]:
    """Sentiment GDELT par pays et par jour. `pays` en code FIPS (US, FR, GM...)."""
    return conn.execute(
        """
        SELECT code_pays, date_sentiment, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen
        FROM sentiment_quotidien
        WHERE (%(pays)s::text IS NULL OR code_pays = %(pays)s)
          AND (%(debut)s::date IS NULL OR date_sentiment >= %(debut)s)
          AND (%(fin)s::date IS NULL OR date_sentiment <= %(fin)s)
        ORDER BY date_sentiment DESC, code_pays
        LIMIT %(limite)s
        """,
        {"pays": pays and pays.upper(), "debut": debut, "fin": fin, "limite": limite},
    ).fetchall()


@app.get("/signaux", tags=["Signaux"])
def signaux(
    conn: Base,
    jour: date | None = None,
    marche: str | None = None,
    ticker: str | None = None,
    limite: Limite = LIMITE_DEFAUT,
) -> list[dict]:
    """Signaux du modèle, avec leur explication. Vide tant qu'aucun modèle n'a tourné."""
    return conn.execute(
        """
        SELECT sg.date_signal, a.ticker, m.code AS marche, sg.direction, sg.probabilite,
               sg.explication, md.nom AS modele, md.version
        FROM signal sg
        JOIN actif a USING (actif_id)
        JOIN marche m ON m.marche_id = a.marche_id
        JOIN modele md USING (modele_id)
        WHERE (%(jour)s::date IS NULL OR sg.date_signal = %(jour)s)
          AND (%(marche)s::text IS NULL OR m.code = %(marche)s)
          AND (%(ticker)s::text IS NULL OR a.ticker = %(ticker)s)
        ORDER BY sg.date_signal DESC, sg.probabilite DESC
        LIMIT %(limite)s
        """,
        {"jour": jour, "marche": marche, "ticker": ticker and ticker.upper(), "limite": limite},
    ).fetchall()


@app.get("/dataset", tags=["Données agrégées"])
def dataset(
    conn: Base,
    jour: date | None = None,
    marche: str | None = None,
    ticker: str | None = None,
    limite: Limite = LIMITE_DEFAUT,
    decalage: Decalage = 0,
) -> list[dict]:
    """Table finale : cours, macro et sentiment réunis, une ligne par actif et par jour."""
    try:
        return conn.execute(
            """
            SELECT *
            FROM dataset_quotidien
            WHERE (%(jour)s::date IS NULL OR date_cours = %(jour)s)
              AND (%(marche)s::text IS NULL OR marche = %(marche)s)
              AND (%(ticker)s::text IS NULL OR ticker = %(ticker)s)
            ORDER BY date_cours DESC, ticker
            LIMIT %(limite)s OFFSET %(decalage)s
            """,
            {"jour": jour, "marche": marche, "ticker": ticker and ticker.upper(),
             "limite": limite, "decalage": decalage},
        ).fetchall()
    except psycopg.errors.ObjectNotInPrerequisiteState:
        raise HTTPException(503, "table finale non construite : lancer python aggregate.py dataset") from None
