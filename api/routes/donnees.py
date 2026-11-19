"""Routes du profil lecteur : macroéconomie, sentiment, dataset, signaux, trades simulés."""
from datetime import date
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from api import base
from api.base import Filtres, lire, lire_page
from api.documentation import LECTEUR, LECTEUR_FILTRES, page_de, reponses
from api.routes.communs import (Pagination, code_marche, code_pays, date_debut, date_fin,
                                pagination, ticker_filtre)
from api.schemas import Indicateur, LigneDataset, Observation, Page, Sentiment, Signal, Trade
from api.securite import lecteur

router = APIRouter(dependencies=[Depends(lecteur)])


# ----------------------------- Macroéconomie --------------------------------
@router.get("/indicateurs", response_model=Page[Indicateur], tags=["Macroéconomie et sentiment"],
            summary="Indicateurs macroéconomiques et énergie",
            description="VIX, pétrole WTI et Brent, gaz Henry Hub, taux de la Fed (FRED), "
                        "inflation de la zone euro (BCE), avec la date de leur dernière observation.",
            responses=reponses(page_de(Indicateur, 6), *LECTEUR))
def indicateurs(
    perimetre: Literal["US", "ZONE_EURO", "MONDE"] | None = Query(None, description="Périmètre géographique."),
    frequence: Literal["J", "M"] | None = Query(None, description="J = quotidien, M = mensuel."),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    f = Filtres()
    f.ajouter("i.perimetre = %s", perimetre)
    f.ajouter("i.frequence = %s", frequence)
    return lire_page(conn,
                     "i.code_indicateur, i.libelle, i.unite, i.frequence, i.perimetre, "
                     "i.code_source AS source, i.delai_publication_jours, "
                     "(SELECT max(o.date_observation) FROM observation_indicateur o "
                     " WHERE o.code_indicateur = i.code_indicateur) AS derniere_observation",
                     "indicateur i", f, "i.code_indicateur", p.limit, p.offset)


@router.get("/indicateurs/{code}/observations", response_model=Page[Observation],
            tags=["Macroéconomie et sentiment"],
            summary="Observations d'un indicateur",
            description="Valeurs d'un indicateur, de la plus ancienne à la plus récente. "
                        "`date_disponibilite` est le premier jour où la valeur était connue : "
                        "c'est elle que le modèle utilise, pour éviter toute fuite d'information (RG15).",
            responses=reponses(page_de(Observation, 1510), *LECTEUR_FILTRES, 404,
                               message_404="Indicateur introuvable : PETROLE."))
def observations(
    code: str = Path(..., pattern=r"^[A-Z_]{1,20}$", description="Code de l'indicateur.",
                     examples=["WTI"]),
    debut: date | None = date_debut(),
    fin: date | None = date_fin(),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    if not lire(conn, "SELECT 1 FROM indicateur WHERE code_indicateur = %s", [code]):
        raise HTTPException(404, f"Indicateur introuvable : {code}.")
    f = Filtres()
    f.ajouter("code_indicateur = %s", code)
    f.ajouter("date_observation >= %s", debut)
    f.ajouter("date_observation <= %s", fin)
    return lire_page(conn, "date_observation, valeur, date_disponibilite",
                     "observation_indicateur", f, "date_observation", p.limit, p.offset)


@router.get("/sentiment", response_model=Page[Sentiment], tags=["Macroéconomie et sentiment"],
            summary="Sentiment de l'actualité par pays et par jour",
            description="Agrégats GDELT 2.0 : nombre d'événements et de mentions, ton moyen, "
                        "score Goldstein moyen. Aucune donnée personnelle (agrégat national).",
            responses=reponses(page_de(Sentiment, 4200), *LECTEUR_FILTRES))
def sentiment(
    pays: str | None = code_pays(),
    debut: date | None = date_debut(),
    fin: date | None = date_fin(),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    base.verifier_code(conn, "pays", pays)
    f = Filtres()
    f.ajouter("code_pays = %s", pays)
    f.ajouter("jour >= %s", debut)
    f.ajouter("jour <= %s", fin)
    return lire_page(conn, "code_pays, jour, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen",
                     "sentiment_quotidien", f, "jour, code_pays", p.limit, p.offset)


# ----------------------------- Dataset --------------------------------------
COLONNES_DATASET = (
    "ticker, jour, code_marche, code_place, code_pays, code_secteur, type_actif, "
    "ouverture, plus_haut, plus_bas, cloture, cloture_ajustee, volume, source_cours, "
    "vix, petrole_wti, petrole_brent, gaz_henry_hub, taux_fed, inflation_zone_euro, "
    "sentiment_jour, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen"
)


@router.get("/dataset", response_model=Page[LigneDataset], tags=["Dataset et signaux"],
            summary="Table finale du modèle (dataset_quotidien)",
            description="Une ligne par actif et par jour de cotation : cours consolidé, dernière "
                        "valeur disponible de chaque indicateur (RG15) et sentiment du pays de la "
                        "place la veille (RG16). Trié par jour puis ticker.",
            responses=reponses(page_de(LigneDataset, 98450), *LECTEUR_FILTRES))
def dataset(
    jour: date | None = Query(None, description="Un seul jour, ISO 8601.", examples=["2026-11-16"]),
    debut: date | None = date_debut(),
    fin: date | None = date_fin(),
    marche: str | None = code_marche(),
    ticker: str | None = ticker_filtre(),
    pays: str | None = code_pays(),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    base.verifier_code(conn, "marche", marche)
    base.verifier_code(conn, "pays", pays)
    f = Filtres()
    f.ajouter("jour = %s", jour)
    f.ajouter("jour >= %s", debut)
    f.ajouter("jour <= %s", fin)
    f.ajouter("code_marche = %s", marche)
    f.ajouter("ticker = %s", ticker)
    f.ajouter("code_pays = %s", pays)
    return lire_page(conn, COLONNES_DATASET, "dataset_quotidien", f, "jour, ticker",
                     p.limit, p.offset)


# ----------------------------- Signaux et trades ----------------------------
@router.get("/signaux", response_model=Page[Signal], tags=["Dataset et signaux"],
            summary="Signaux explicables du modèle",
            description="Décision ACHAT, VENTE ou NEUTRE par actif et par jour, probabilité de "
                        "hausse et explication (contributions des variables). Liste vide tant "
                        "qu'aucun modèle n'a été entraîné (bloc 2).",
            responses=reponses(page_de(Signal, 1), *LECTEUR_FILTRES))
def signaux(
    ticker: str | None = ticker_filtre(),
    jour: date | None = Query(None, description="Un seul jour, ISO 8601.", examples=["2026-11-16"]),
    debut: date | None = date_debut(),
    fin: date | None = date_fin(),
    marche: str | None = code_marche(),
    decision: Literal["ACHAT", "VENTE", "NEUTRE"] | None = Query(None, description="Type de signal."),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    base.verifier_code(conn, "marche", marche)
    f = Filtres()
    f.ajouter("a.ticker = %s", ticker)
    f.ajouter("sg.jour = %s", jour)
    f.ajouter("sg.jour >= %s", debut)
    f.ajouter("sg.jour <= %s", fin)
    f.ajouter("a.code_marche = %s", marche)
    f.ajouter("sg.decision = %s", decision)
    return lire_page(conn,
                     "a.ticker, sg.jour, sg.decision, sg.probabilite_hausse, sg.resume_explication, "
                     "sg.explication, m.nom AS modele, m.version AS version_modele, "
                     "m.code_marche AS code_marche_modele",
                     "signal sg JOIN actif a ON a.id_actif = sg.id_actif "
                     "JOIN modele m ON m.id_modele = sg.id_modele",
                     f, "sg.jour, a.ticker, m.nom, m.version", p.limit, p.offset)


@router.get("/trades", response_model=Page[Trade], tags=["Dataset et signaux"],
            summary="Trades simulés (paper trading)",
            description="Trades fictifs déclenchés par les signaux : jamais d'ordre réel. "
                        "`rendement` est null tant que le trade est ouvert. Liste vide tant "
                        "qu'aucun modèle n'a tourné.",
            responses=reponses(page_de(Trade, 1), *LECTEUR_FILTRES))
def trades(
    ticker: str | None = ticker_filtre(),
    debut: date | None = Query(None, description="Date d'entrée minimale, ISO 8601.",
                               examples=["2026-01-02"]),
    fin: date | None = Query(None, description="Date d'entrée maximale, ISO 8601.",
                             examples=["2026-11-16"]),
    ouvert: bool | None = Query(None, description="true : trades encore ouverts ; false : clôturés."),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    f = Filtres()
    f.ajouter("a.ticker = %s", ticker)
    f.ajouter("t.date_entree >= %s", debut)
    f.ajouter("t.date_entree <= %s", fin)
    f.ajouter("(t.date_sortie IS NULL) = %s", ouvert)
    return lire_page(conn,
                     "a.ticker, sg.jour AS jour_signal, t.sens, t.date_entree, t.prix_entree, "
                     "t.quantite, t.date_sortie, t.prix_sortie, t.frais, t.rendement",
                     "trade_simule t JOIN signal sg ON sg.id_signal = t.id_signal "
                     "JOIN actif a ON a.id_actif = sg.id_actif",
                     f, "t.date_entree, a.ticker", p.limit, p.offset)
