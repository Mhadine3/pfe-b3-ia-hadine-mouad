"""Réglages partagés par toutes les sources."""
import os

import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

load_dotenv()

N = 10  # nombre de lignes affichées par source
# User-Agent descriptif avec contact, comme le demandent Wikipedia et la plupart des sites
UA = (
    "pfe-b3-ia-hadine-mouad/1.0 "
    "(+https://github.com/Mhadine3/pfe-b3-ia-hadine-mouad; projet etudiant ECE Lyon)"
)
HEADERS = {"User-Agent": UA}
TIMEOUT = (10, 90)  # (connexion, lecture) en secondes


def session() -> requests.Session:
    """Session HTTP avec 3 nouvelles tentatives espacées en cas d'erreur réseau."""
    s = requests.Session()
    s.headers.update(HEADERS)
    retry = Retry(
        total=3,
        backoff_factor=2,  # attend 2 s, 4 s, 8 s entre les essais
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def env(name: str, default: str | None = None) -> str | None:
    """Lit une variable du fichier .env (clés d'API, projet GCP...)."""
    value = os.getenv(name, default)
    return value if value else default
