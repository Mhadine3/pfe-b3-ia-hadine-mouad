"""Routes du profil lecteur : authentification, référentiels, actifs et cours."""
from datetime import date
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query

from api import base
from api.base import Filtres, lire, lire_page
from api.documentation import LECTEUR, LECTEUR_FILTRES, exemple_de, page_de, reponses
from api.routes.communs import (Pagination, code_marche, date_debut, date_fin, pagination,
                                ticker_chemin)
from api.schemas import Actif, Cours, Indice, Marche, Moi, Page, Pays, Place, Secteur
from api.securite import Profil, lecteur

# Toutes les routes de ce fichier exigent au moins le profil lecteur
router = APIRouter(dependencies=[Depends(lecteur)])


@router.get("/moi", response_model=Moi, tags=["Authentification"],
            summary="Profil de la clé utilisée",
            description="Indique le profil (`lecteur` ou `admin`) et le nom technique de la clé "
                        "envoyée dans `X-API-Key`. Permet de vérifier une clé sans lire de données.",
            responses=reponses(exemple_de(Moi), 401, 429))
def moi(profil: Profil = Depends(lecteur)):
    return Moi(profil=profil.role, nom_cle=profil.nom, routes_admin=profil.role == "admin")


# ----------------------------- Référentiels ---------------------------------
@router.get("/marches", response_model=Page[Marche], tags=["Référentiels"],
            summary="Marchés de modélisation",
            description="Les marchés pour lesquels un modèle est entraîné (US, EU, ENERGIE), "
                        "avec le nombre d'actifs rattachés.",
            responses=reponses(page_de(Marche, 3), *LECTEUR))
def marches(p: Pagination = Depends(pagination), conn: psycopg.Connection = Depends(base.connexion)):
    return lire_page(conn,
                     "m.code_marche, m.libelle, m.description, "
                     "(SELECT count(*) FROM actif a WHERE a.code_marche = m.code_marche) AS nb_actifs",
                     "marche m", Filtres(), "m.code_marche", p.limit, p.offset)


@router.get("/places", response_model=Page[Place], tags=["Référentiels"],
            summary="Places de cotation",
            description="Places de cotation (suffixe du ticker EODHD), devise, fuseau horaire et pays.",
            responses=reponses(page_de(Place, 7), *LECTEUR))
def places(p: Pagination = Depends(pagination), conn: psycopg.Connection = Depends(base.connexion)):
    return lire_page(conn, "code_place, nom, devise, fuseau_horaire, code_pays",
                     "place_cotation", Filtres(), "code_place", p.limit, p.offset)


@router.get("/secteurs", response_model=Page[Secteur], tags=["Référentiels"],
            summary="Secteurs GICS",
            description="Nomenclature GICS à deux chiffres, libellés anglais et français.",
            responses=reponses(page_de(Secteur, 11), *LECTEUR))
def secteurs(p: Pagination = Depends(pagination), conn: psycopg.Connection = Depends(base.connexion)):
    return lire_page(conn, "code_secteur, libelle_gics, libelle_fr", "secteur", Filtres(),
                     "code_secteur", p.limit, p.offset)


@router.get("/indices", response_model=Page[Indice], tags=["Référentiels"],
            summary="Indices boursiers",
            description="Indices dont la composition est scrapée sur Wikipedia (S&P 500, CAC 40, "
                        "Euro Stoxx 50), avec le nombre de membres actuels.",
            responses=reponses(page_de(Indice, 3), *LECTEUR))
def indices(p: Pagination = Depends(pagination), conn: psycopg.Connection = Depends(base.connexion)):
    return lire_page(conn,
                     "i.code_indice, i.nom, (SELECT count(*) FROM composition_indice ci "
                     "WHERE ci.code_indice = i.code_indice AND ci.date_fin IS NULL) AS nb_actifs",
                     "indice i", Filtres(), "i.code_indice", p.limit, p.offset)


@router.get("/pays", response_model=Page[Pays], tags=["Référentiels"],
            summary="Pays du périmètre",
            description="Pays des places de cotation et du sentiment GDELT (codes ISO 3166-1).",
            responses=reponses(page_de(Pays, 7), *LECTEUR))
def pays(p: Pagination = Depends(pagination), conn: psycopg.Connection = Depends(base.connexion)):
    return lire_page(conn, "code_pays, nom, zone_euro", "pays", Filtres(), "code_pays",
                     p.limit, p.offset)


# ----------------------------- Actifs ---------------------------------------
COLONNES_ACTIF = (
    "a.ticker, a.symbole, a.nom, a.type_actif, a.code_place, a.code_marche, a.code_secteur, "
    "s.libelle_fr AS secteur, "
    "ARRAY(SELECT ci.code_indice FROM composition_indice ci "
    "      WHERE ci.id_actif = a.id_actif AND ci.date_fin IS NULL ORDER BY 1) AS indices"
)
DEPUIS_ACTIF = "actif a LEFT JOIN secteur s ON s.code_secteur = a.code_secteur"


@router.get("/actifs", response_model=Page[Actif], tags=["Actifs et cours"],
            summary="Univers d'actifs",
            description="Actions et ETF suivis, filtrables par marché, secteur, indice, place et type. "
                        "Un code de filtre inconnu renvoie 400 avec la liste des valeurs possibles.",
            responses=reponses(page_de(Actif, 92), *LECTEUR_FILTRES))
def actifs(
    marche: str | None = code_marche(),
    secteur: int | None = Query(None, ge=10, le=99, description="Code secteur GICS (10 = Énergie).",
                                examples=[10]),
    indice: str | None = Query(None, pattern=r"^[A-Z0-9]{1,10}$",
                               description="Code indice : SP500, CAC40 ou SX5E.", examples=["CAC40"]),
    place: str | None = Query(None, pattern=r"^[A-Z]{1,10}$",
                              description="Code place : US, PA, XETRA...", examples=["PA"]),
    type_actif: Literal["ACTION", "ETF"] | None = Query(None, description="ACTION ou ETF."),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_code(conn, "marche", marche)
    base.verifier_code(conn, "secteur", secteur)
    base.verifier_code(conn, "indice", indice)
    base.verifier_code(conn, "place", place)
    f = Filtres()
    f.ajouter("a.code_marche = %s", marche)
    f.ajouter("a.code_secteur = %s", secteur)
    f.ajouter("a.code_place = %s", place)
    f.ajouter("a.type_actif = %s", type_actif)
    f.ajouter("EXISTS (SELECT 1 FROM composition_indice ci WHERE ci.id_actif = a.id_actif "
              "AND ci.date_fin IS NULL AND ci.code_indice = %s)", indice)
    return lire_page(conn, COLONNES_ACTIF, DEPUIS_ACTIF, f, "a.ticker", p.limit, p.offset)


def id_actif(conn: psycopg.Connection, ticker: str) -> int:
    """Identifiant interne d'un actif (jamais renvoyé au client), ou 404."""
    lignes = lire(conn, "SELECT id_actif FROM actif WHERE ticker = %s", [ticker])
    if not lignes:
        raise HTTPException(404, f"Actif introuvable : {ticker}.")
    return lignes[0]["id_actif"]


@router.get("/actifs/{ticker}", response_model=Actif, tags=["Actifs et cours"],
            summary="Un actif par son ticker",
            description="Fiche d'un actif : nom, place, marché, secteur, indices dont il est membre.",
            responses=reponses(exemple_de(Actif), *LECTEUR, 404))
def actif(ticker: str = ticker_chemin(), conn: psycopg.Connection = Depends(base.connexion)):
    lignes = lire(conn, f"SELECT {COLONNES_ACTIF} FROM {DEPUIS_ACTIF} WHERE a.ticker = %s", [ticker])
    if not lignes:
        raise HTTPException(404, f"Actif introuvable : {ticker}.")
    return lignes[0]


@router.get("/actifs/{ticker}/cours", response_model=Page[Cours], tags=["Actifs et cours"],
            summary="Cours consolidés d'un actif",
            description="Un cours par jour de cotation, du plus ancien au plus récent. Quand deux "
                        "sources donnent le même jour, la source prioritaire l'emporte (EODHD puis "
                        "DoltHub, règle RG11).",
            responses=reponses(page_de(Cours, 1480), *LECTEUR_FILTRES, 404))
def cours(
    ticker: str = ticker_chemin(),
    debut: date | None = date_debut(),
    fin: date | None = date_fin(),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    f = Filtres()
    f.ajouter("c.id_actif = %s", id_actif(conn, ticker))
    f.ajouter("c.jour >= %s", debut)
    f.ajouter("c.jour <= %s", fin)
    return lire_page(conn,
                     "c.jour, c.ouverture, c.plus_haut, c.plus_bas, c.cloture, c.cloture_ajustee, "
                     "c.volume, c.code_source AS source",
                     "cours_consolide c", f, "c.jour", p.limit, p.offset)
