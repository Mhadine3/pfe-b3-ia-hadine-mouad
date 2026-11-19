"""Routes du profil admin : journal des chargements et contrôle qualité des sources.

Un lecteur qui les appelle reçoit 403 : sa clé est valide, mais son profil ne suffit pas.
"""
from datetime import date
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, Query

from api import base
from api.base import Filtres, lire_page
from api.documentation import ADMIN, page_de, reponses
from api.routes.communs import Pagination, date_debut, date_fin, pagination, ticker_filtre
from api.schemas import Chargement, EcartSources, Page
from api.securite import admin

router = APIRouter(dependencies=[Depends(admin)], tags=["Administration"])


@router.get("/chargements", response_model=Page[Chargement],
            summary="Journal des chargements",
            description="Chaque exécution d'une étape de `aggregate.py` : lignes lues, écrites, "
                        "déjà présentes (preuve d'idempotence) et rejetées par motif. "
                        "Du plus récent au plus ancien. Profil `admin` requis.",
            responses=reponses(page_de(Chargement, 37), *ADMIN))
def chargements(
    etape: str | None = Query(None, pattern=r"^[a-z_]{1,20}$",
                              description="Étape : univers, macro, dolthub, eodhd, gdelt, dataset.",
                              examples=["eodhd"]),
    statut: Literal["EN_COURS", "SUCCES", "ECHEC"] | None = Query(None, description="Statut de l'exécution."),
    debut: date | None = date_debut(),
    fin: date | None = date_fin(),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    f = Filtres()
    f.ajouter("e.etape = %s", etape)
    f.ajouter("e.statut = %s", statut)
    f.ajouter("e.debut::date >= %s", debut)
    f.ajouter("e.debut::date <= %s", fin)
    return lire_page(conn,
                     "e.id_execution, e.etape, e.code_source AS source, e.fichier_brut, e.debut, "
                     "e.fin, e.statut, e.lignes_lues, e.lignes_ecrites, e.lignes_deja_presentes, "
                     "e.message, "
                     "COALESCE((SELECT json_agg(json_build_object('motif', r.code_motif, "
                     "  'libelle', m.libelle, 'nb_lignes', r.nb_lignes) ORDER BY r.code_motif) "
                     "  FROM rejet_chargement r JOIN motif_rejet m ON m.code_motif = r.code_motif "
                     "  WHERE r.id_execution = e.id_execution), '[]'::json) AS rejets",
                     "execution_chargement e", f, "e.debut DESC, e.id_execution DESC",
                     p.limit, p.offset)


@router.get("/controles/ecarts-sources", response_model=Page[EcartSources],
            summary="Écarts de clôture entre sources",
            description="Contrôle qualité : pour un même actif et un même jour, écart entre les "
                        "clôtures données par deux sources (EODHD et DoltHub). Trié du plus grand "
                        "écart au plus petit. Profil `admin` requis.",
            responses=reponses(page_de(EcartSources, 12), *ADMIN))
def ecarts_sources(
    ticker: str | None = ticker_filtre(),
    debut: date | None = date_debut(),
    fin: date | None = date_fin(),
    ecart_min_pct: float | None = Query(None, ge=0, le=100,
                                        description="Ne garder que les écarts d'au moins ce pourcentage.",
                                        examples=[1.0]),
    p: Pagination = Depends(pagination),
    conn: psycopg.Connection = Depends(base.connexion),
):
    base.verifier_periode(debut, fin)
    f = Filtres()
    f.ajouter("a.ticker = %s", ticker)
    f.ajouter("e.jour >= %s", debut)
    f.ajouter("e.jour <= %s", fin)
    f.ajouter("e.ecart_pct >= %s", ecart_min_pct)
    return lire_page(conn,
                     "a.ticker, e.jour, e.source_1, e.cloture_1, e.source_2, e.cloture_2, e.ecart_pct",
                     "ecart_sources_cours e JOIN actif a ON a.id_actif = e.id_actif",
                     f, "e.ecart_pct DESC, e.jour, a.ticker", p.limit, p.offset)
