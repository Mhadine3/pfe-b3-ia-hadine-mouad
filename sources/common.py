"""Réglages partagés par toutes les sources."""
import logging
import os
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

load_dotenv()

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_SQL = RACINE / "sql"

N = 10  # nombre de lignes affichées par source en mode aperçu
# User-Agent descriptif avec contact, comme le demandent Wikipedia et la plupart des sites
UA = (
    "pfe-b3-ia-hadine-mouad/1.0 "
    "(+https://github.com/Mhadine3/pfe-b3-ia-hadine-mouad; projet etudiant ECE Lyon)"
)
HEADERS = {"User-Agent": UA}
TIMEOUT = (10, 90)  # (connexion, lecture) en secondes

# Journal commun : extract.py le configure (console + fichier logs/).
log = logging.getLogger("extraction")


class SourceError(Exception):
    """Erreur prévue d'une source (quota, délai, page modifiée, fichier absent...).

    Le message est destiné au journal : il doit être clair et ne jamais
    contenir de secret (clé d'API, mot de passe).
    """


# Un "lot" = un fichier brut à sauvegarder : (dossier de la source, nom, données)
Lot = tuple[str, str, pd.DataFrame]


def session() -> requests.Session:
    """Session HTTP avec 3 nouvelles tentatives espacées en cas d'erreur réseau."""
    s = requests.Session()
    s.headers.update(HEADERS)
    retry = Retry(
        total=3,
        backoff_factor=2,  # attend 2 s, 4 s, 8 s entre les essais
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        raise_on_status=False,  # après les essais, on lit nous-mêmes le code HTTP
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def env(name: str, default: str | None = None) -> str | None:
    """Lit une variable du fichier .env (clés d'API, projet GCP...)."""
    value = os.getenv(name, default)
    return value if value else default


def env_liste(name: str, default: str) -> list[str]:
    """Lit une liste séparée par des virgules (ex. EODHD_TICKERS=AAPL.US,TTE.PA)."""
    return [x.strip() for x in env(name, default).split(",") if x.strip()]


def lire_sql(nom_fichier: str) -> str:
    """Lit une requête versionnée dans le dossier sql/."""
    chemin = DOSSIER_SQL / nom_fichier
    if not chemin.exists():
        raise SourceError(f"fichier de requête introuvable : sql/{nom_fichier}")
    return chemin.read_text(encoding="utf-8")


def get_http(http: requests.Session, url: str, quoi: str, **kwargs) -> requests.Response:
    """GET avec traduction des erreurs réseau en SourceError.

    `quoi` décrit la ressource dans le message (jamais l'URL complète, qui
    peut contenir une clé d'API en paramètre).
    """
    try:
        r = http.get(url, timeout=kwargs.pop("timeout", TIMEOUT), **kwargs)
    except requests.exceptions.Timeout:
        raise SourceError(f"{quoi} : délai de réponse dépassé") from None
    except requests.exceptions.RetryError:
        raise SourceError(f"{quoi} : échec après plusieurs tentatives (quota ou serveur)") from None
    except requests.exceptions.ConnectionError:
        raise SourceError(f"{quoi} : connexion impossible (réseau coupé ?)") from None

    if r.status_code == 429:
        raise SourceError(f"{quoi} : quota dépassé (HTTP 429) malgré les nouvelles tentatives")
    if r.status_code in (401, 403):
        raise SourceError(f"{quoi} : accès refusé (HTTP {r.status_code}), jeton invalide ou périmé ?")
    if r.status_code >= 400:
        raise SourceError(f"{quoi} : erreur HTTP {r.status_code}")
    return r
