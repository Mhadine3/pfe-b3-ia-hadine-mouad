"""Paramètres partagés par les routes : pagination, dates, codes.

Les motifs (pattern) refusent dès l'entrée toute valeur mal formée : 422.
"""
from dataclasses import dataclass
from fastapi import Path, Query

from api import config

MOTIF_TICKER = r"^[A-Z0-9][A-Z0-9.\-]{0,31}$"


@dataclass
class Pagination:
    limit: int
    offset: int


def pagination(
    limit: int = Query(config.LIMITE_DEFAUT, ge=1, le=config.LIMITE_MAX,
                       description=f"Nombre de lignes par page (1 à {config.LIMITE_MAX})."),
    offset: int = Query(0, ge=0, le=100_000_000,
                        description="Nombre de lignes à sauter (0 = première page)."),
) -> Pagination:
    return Pagination(limit, offset)


def ticker_chemin():
    return Path(..., pattern=MOTIF_TICKER, description="Ticker EODHD en majuscules (symbole.place).",
                examples=["TTE.PA"])


def ticker_filtre():
    return Query(None, pattern=MOTIF_TICKER, description="Ticker EODHD (symbole.place).",
                 examples=["XOM.US"])


def date_debut():
    return Query(None, description="Date de début incluse, ISO 8601 (AAAA-MM-JJ).",
                 examples=["2026-01-02"])


def date_fin():
    return Query(None, description="Date de fin incluse, ISO 8601 (AAAA-MM-JJ).",
                 examples=["2026-11-16"])


def code_marche():
    return Query(None, pattern=r"^[A-Z_]{1,10}$", description="Code marché : US, EU ou ENERGIE.",
                 examples=["ENERGIE"])


def code_pays():
    return Query(None, pattern=r"^[A-Z]{2}$", description="Code pays ISO 3166-1 (US, FR, DE...).",
                 examples=["FR"])

