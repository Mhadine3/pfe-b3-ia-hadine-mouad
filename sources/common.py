"""Réglages partagés par toutes les sources."""
import os

from dotenv import load_dotenv

load_dotenv()

N = 10  # nombre de lignes affichées par source
UA = "pfe-b3-ia-hadine-mouad/1.0 (projet etudiant ECE Lyon)"
HEADERS = {"User-Agent": UA}
TIMEOUT = 30


def env(name: str, default: str | None = None) -> str | None:
    """Lit une variable du fichier .env (clés d'API, projet GCP...)."""
    value = os.getenv(name, default)
    return value if value else default
