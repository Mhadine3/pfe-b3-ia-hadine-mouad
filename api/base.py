"""Accès à la base PostgreSQL, en lecture seule.

Trois protections se cumulent :
1. le rôle api_lecture n'a que le droit SELECT (db/schema.sql) ;
2. la session est ouverte avec default_transaction_read_only=on : même un rôle
   mal configuré ne pourrait pas écrire ;
3. toutes les requêtes sont paramétrées : les valeurs envoyées par le client
   passent par %s, jamais par concaténation dans le texte SQL.
Un délai maximal (statement_timeout) coupe toute requête trop longue.
"""
from collections.abc import Iterator
from datetime import date

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row

from api import config

OPTIONS_SESSION = "-c default_transaction_read_only=on -c statement_timeout=10000"


class BaseNonConfiguree(Exception):
    """DATABASE_URL_API absente du .env."""


def ouvrir() -> psycopg.Connection:
    url = config.url_base()
    if not url:
        raise BaseNonConfiguree()
    return psycopg.connect(url, options=OPTIONS_SESSION, connect_timeout=5,
                           row_factory=dict_row, application_name="pfe-api")


def connexion() -> Iterator[psycopg.Connection]:
    """Dépendance FastAPI : une connexion par requête, fermée à la fin."""
    conn = ouvrir()
    try:
        yield conn
    finally:
        conn.close()


class Filtres:
    """Construit la clause WHERE à partir de conditions écrites dans le code.

    Le texte de chaque condition est fixe (ex. "a.code_marche = %s") ; seule
    la valeur vient du client, et elle est transmise à part, comme paramètre.
    Une condition dont la valeur vaut None (filtre non demandé) est ignorée.
    """

    def __init__(self) -> None:
        self.conditions: list[str] = []
        self.params: list = []

    def ajouter(self, condition: str, valeur) -> None:
        if valeur is not None:
            self.conditions.append(condition)
            self.params.append(valeur)

    def where(self) -> str:
        return " WHERE " + " AND ".join(self.conditions) if self.conditions else ""


def lire(conn: psycopg.Connection, requete: str, params=()) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(requete, params)
        return cur.fetchall()


def lire_page(conn: psycopg.Connection, colonnes: str, depuis: str, filtres: Filtres,
              ordre: str, limit: int, offset: int) -> dict:
    """Renvoie une page de résultats et le nombre total de lignes correspondant aux filtres."""
    where = filtres.where()
    total = lire(conn, f"SELECT count(*) AS n FROM {depuis}{where}", filtres.params)[0]["n"]
    lignes = lire(conn,
                  f"SELECT {colonnes} FROM {depuis}{where} ORDER BY {ordre} LIMIT %s OFFSET %s",
                  [*filtres.params, limit, offset])
    suivant = offset + limit if offset + limit < total else None
    return {"total": total, "limit": limit, "offset": offset,
            "offset_suivant": suivant, "elements": lignes}


# ---------------------------------------------------------------------------
# Validation des filtres qui demande la base : 400 avec un message explicite
# ---------------------------------------------------------------------------
# (table, colonne, libellé) : noms écrits dans le code, jamais fournis par le client
REFERENTIELS = {
    "marche": ("marche", "code_marche", "Marché"),
    "place": ("place_cotation", "code_place", "Place de cotation"),
    "secteur": ("secteur", "code_secteur", "Secteur"),
    "indice": ("indice", "code_indice", "Indice"),
    "pays": ("pays", "code_pays", "Pays"),
}


def verifier_code(conn: psycopg.Connection, referentiel: str, valeur) -> None:
    """400 si un code de filtre n'existe pas, avec la liste des valeurs possibles."""
    if valeur is None:
        return
    table, colonne, libelle = REFERENTIELS[referentiel]
    codes = [str(l["code"]) for l in
             lire(conn, f"SELECT {colonne} AS code FROM {table} ORDER BY 1")]
    if str(valeur) not in codes:
        raise HTTPException(400, f"{libelle} inconnu : {valeur}. "
                                 f"Valeurs possibles : {', '.join(codes)}.")


def verifier_periode(debut: date | None, fin: date | None) -> None:
    if debut and fin and debut > fin:
        raise HTTPException(400, f"Période invalide : debut ({debut}) est après fin ({fin}).")
