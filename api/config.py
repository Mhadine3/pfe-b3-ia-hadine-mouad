"""Réglages de l'API, lus dans les variables d'environnement (fichier .env).

Aucun secret n'a de valeur par défaut dans le code : sans DATABASE_URL_API
la base est déclarée indisponible, sans clé configurée aucune requête
protégée n'est acceptée.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent
load_dotenv(RACINE / ".env")


def texte(nom: str, defaut: str = "") -> str:
    return os.getenv(nom, defaut).strip()


def entier(nom: str, defaut: int) -> int:
    try:
        return int(os.getenv(nom, defaut))
    except ValueError:
        return defaut


# Pagination : taille de page par défaut et maximum (OWASP API4, consommation de ressources)
LIMITE_DEFAUT = 100
LIMITE_MAX = 1000

# Dossier des journaux d'accès (modifiable pour les tests)
DOSSIER_LOGS = Path(texte("API_DOSSIER_LOGS") or RACINE / "logs")


def url_base() -> str:
    """Connexion de l'API : rôle api_lecture, en lecture seule."""
    return texte("DATABASE_URL_API")


def limite_par_minute() -> int:
    """Nombre de requêtes autorisées par minute et par clé (ou par IP sans clé)."""
    return entier("API_LIMITE_PAR_MINUTE", 120)


def origines_cors() -> list[str]:
    """Sites web autorisés à appeler l'API depuis un navigateur. Vide = aucun."""
    return [o.strip() for o in texte("API_CORS_ORIGINES").split(",") if o.strip()]
