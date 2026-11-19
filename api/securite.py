"""Authentification, autorisation et limitation de débit.

Authentification : le client envoie sa clé dans l'en-tête X-API-Key.
La clé n'est jamais stockée : le fichier .env ne contient que son empreinte
SHA-256, sous la forme  nom:empreinte  (nom = identifiant technique, non nominatif).

    API_CLES_LECTEUR=media-redaction:3f5c...,notebook-analyse:9ab1...
    API_CLES_ADMIN=developpeur:c2d4...

Autorisation : deux profils, ordonnés. Un admin a tous les droits d'un lecteur.
    pas de clé ou clé inconnue      -> 401
    clé valide, profil insuffisant  -> 403
    trop de requêtes                -> 429
"""
import hashlib
import hmac
import logging
import re
import threading
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from api import config
from api.journal import ip_tronquee

log = logging.getLogger("api")

# Profils et niveau de droits : plus le nombre est grand, plus le profil a de droits
NIVEAUX = {"lecteur": 1, "admin": 2}
VARIABLES = {"lecteur": "API_CLES_LECTEUR", "admin": "API_CLES_ADMIN"}

# Déclare le schéma de sécurité « apiKey » dans la documentation OpenAPI.
# auto_error=False : c'est nous qui renvoyons le 401, avec un message en français.
schema_cle = APIKeyHeader(
    name="X-API-Key",
    scheme_name="CleAPI",
    description="Clé d'API personnelle, à demander à l'administrateur "
                "(créée avec `python -m api.cles nouvelle --role lecteur`).",
    auto_error=False,
)

EMPREINTE_VALIDE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class Profil:
    role: str  # lecteur ou admin
    nom: str   # identifiant technique de la clé (ex. media-redaction)


def empreinte(cle: str) -> str:
    """Empreinte SHA-256 d'une clé, en hexadécimal."""
    return hashlib.sha256(cle.encode("utf-8")).hexdigest()


def cles_configurees() -> list[tuple[str, str, str]]:
    """Lit les empreintes dans l'environnement : liste de (empreinte, rôle, nom)."""
    cles = []
    for role, variable in VARIABLES.items():
        for entree in config.texte(variable).split(","):
            if not entree.strip():
                continue
            nom, _, hachee = entree.strip().rpartition(":")
            hachee = hachee.lower()
            if not nom or not EMPREINTE_VALIDE.match(hachee):
                log.warning("Entrée ignorée dans %s : format attendu nom:empreinte_sha256", variable)
                continue
            cles.append((hachee, role, nom))
    return cles


def identifier(cle: str) -> Profil | None:
    """Retrouve le profil d'une clé, ou None si elle est inconnue."""
    recue = empreinte(cle)
    trouve = None
    for hachee, role, nom in cles_configurees():
        # compare_digest : comparaison en temps constant (pas d'attaque par mesure du temps)
        if hmac.compare_digest(recue, hachee):
            # si une clé figure dans les deux listes, on garde le profil le plus élevé
            if trouve is None or NIVEAUX[role] > NIVEAUX[trouve.role]:
                trouve = Profil(role, nom)
    return trouve


# ---------------------------------------------------------------------------
# Limitation de débit : fenêtre fixe d'une minute, en mémoire
# Limite par processus : avec plusieurs workers uvicorn, chacun a ses compteurs
# (usage local prévu : un seul worker). Les compteurs des minutes passées sont
# effacés à chaque changement de minute, pour que la mémoire ne grossisse pas.
# ---------------------------------------------------------------------------
_compteurs: dict[str, tuple[int, int]] = {}  # identifiant -> (minute, nombre de requêtes)
_verrou = threading.Lock()
_minute_courante = -1


def verifier_debit(identifiant: str) -> None:
    """Lève une erreur 429 si l'identifiant dépasse la limite de la minute en cours."""
    minute = int(time.time() // 60)
    with _verrou:
        global _minute_courante
        if minute != _minute_courante:  # nouvelle minute : on oublie les anciennes
            _compteurs.clear()
            _minute_courante = minute
        debut, nombre = _compteurs.get(identifiant, (minute, 0))
        if debut != minute:  # nouvelle minute : on repart de zéro
            debut, nombre = minute, 0
        nombre += 1
        _compteurs[identifiant] = (debut, nombre)
    if nombre > config.limite_par_minute():
        attente = 60 - int(time.time() % 60)
        raise HTTPException(
            status_code=429,
            detail=f"Trop de requêtes : {config.limite_par_minute()} par minute au maximum. "
                   f"Réessayer dans {attente} s.",
            headers={"Retry-After": str(attente)},
        )


def reinitialiser_debit() -> None:
    """Vide les compteurs (utilisé par les tests)."""
    with _verrou:
        _compteurs.clear()


def ip_client(request: Request) -> str:
    return ip_tronquee(request.client.host if request.client else "")


# ---------------------------------------------------------------------------
# Dépendances FastAPI
# ---------------------------------------------------------------------------
def exiger(role_minimum: str):
    """Fabrique la dépendance qui protège une route : authentifie puis autorise."""

    def controle(request: Request, cle: str | None = Security(schema_cle)) -> Profil:
        if not cle:
            verifier_debit("ip:" + ip_client(request))
            raise HTTPException(401, "Clé d'API absente : en-tête X-API-Key requis.",
                                headers={"WWW-Authenticate": "ApiKey"})
        profil = identifier(cle)
        if profil is None:
            verifier_debit("ip:" + ip_client(request))
            raise HTTPException(401, "Clé d'API invalide.",
                                headers={"WWW-Authenticate": "ApiKey"})

        # Lu par le journal d'accès (jamais la clé elle-même)
        request.state.profil = profil.role
        request.state.nom_cle = profil.nom

        verifier_debit("cle:" + profil.nom)
        if NIVEAUX[profil.role] < NIVEAUX[role_minimum]:
            raise HTTPException(403, f"Droits insuffisants : profil « {role_minimum} » requis, "
                                     f"votre clé a le profil « {profil.role} ».")
        return profil

    return controle


lecteur = exiger("lecteur")
admin = exiger("admin")
