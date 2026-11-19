"""Journal d'accès de l'API : logs/api_acces.log.

Une ligne par requête : date, méthode, route, code de réponse, durée,
profil et nom technique de la clé, adresse IP tronquée.
Ne sont jamais écrits (docs/rgpd.md) : la clé, les paramètres de requête,
le corps des réponses, l'adresse IP complète.

Le fichier change chaque nuit (api_acces_AAAA-MM-JJ.log pour les jours passés) :
db/purge_rgpd.py supprime ceux de plus de 180 jours (traitement T2).
"""
import ipaddress
import logging
from logging.handlers import TimedRotatingFileHandler

from api import config

FICHIER = config.DOSSIER_LOGS / "api_acces.log"


def ip_tronquee(ip: str) -> str:
    """Garde le réseau, efface l'hôte : 203.0.113.42 -> 203.0.113.0 ; IPv6 réduite à /48."""
    try:
        adresse = ipaddress.ip_address(ip)
    except ValueError:
        return "inconnue"
    prefixe = 24 if adresse.version == 4 else 48
    return str(ipaddress.ip_network(f"{adresse}/{prefixe}", strict=False).network_address)


def _nom_archive(nom_par_defaut: str) -> str:
    # logs/api_acces.log.2026-11-16  ->  logs/api_acces_2026-11-16.log
    base, _, jour = nom_par_defaut.rpartition(".log.")
    return f"{base}_{jour}.log"


def obtenir_journal() -> logging.Logger:
    """Journal « api », configuré au premier appel."""
    log = logging.getLogger("api")
    if not log.handlers:
        config.DOSSIER_LOGS.mkdir(parents=True, exist_ok=True)
        fichier = TimedRotatingFileHandler(FICHIER, when="midnight", backupCount=0,
                                           encoding="utf-8")
        fichier.namer = _nom_archive
        fichier.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s",
                                               datefmt="%Y-%m-%dT%H:%M:%S%z"))
        log.addHandler(fichier)
        log.setLevel(logging.INFO)
        log.propagate = True  # visible aussi dans la console d'uvicorn
    return log


def ecrire_acces(methode: str, route: str, code: int, duree_ms: float,
                 profil: str, nom_cle: str, ip: str) -> None:
    obtenir_journal().info("%s %s %d %.0fms profil=%s cle=%s ip=%s",
                           methode, route, code, duree_ms, profil, nom_cle, ip)
