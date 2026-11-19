"""Textes et exemples de la documentation OpenAPI (affichée sur /docs).

Regroupés ici pour que les fichiers de routes restent courts et lisibles.
"""
from api import config
from api.schemas import Erreur, ErreurValidation

DESCRIPTION = f"""
API REST **en lecture seule** du projet « Système de signaux de trading explicables par IA »
(PFE Bachelor 3 Développeur Data & IA, ECE Lyon). Commanditaire (fictif) : un média financier
éducatif. Elle met à disposition les données agrégées dans PostgreSQL : référentiels, cours
consolidés, indicateurs macroéconomiques et énergie, sentiment de l'actualité (GDELT), table
finale `dataset_quotidien`, signaux du modèle et trades simulés.

## Authentification
Chaque requête envoie une **clé d'API** dans l'en-tête `X-API-Key` :

    curl -H "X-API-Key: pfe_..." http://127.0.0.1:8000/actifs

Le serveur ne conserve que l'**empreinte SHA-256** de chaque clé (fichier `.env`, hors Git).
Routes publiques, sans clé : `/sante` (état du service, aucune donnée métier) et les pages de
documentation `/docs`, `/redoc`, `/openapi.json` (le contrat de l'API, aucune donnée de la base).
Les exemples de réponse sont illustratifs.

## Autorisation : deux profils
| Profil | Accès |
|---|---|
| `lecteur` | référentiels, actifs, cours, indicateurs, sentiment, dataset, signaux, trades |
| `admin` | tout ce que voit `lecteur`, plus le journal des chargements et le contrôle des écarts entre sources |

## Codes de réponse
| Code | Signification |
|---|---|
| 200 | succès |
| 400 | filtre invalide (code inconnu, période incohérente) |
| 401 | clé absente ou invalide |
| 403 | clé valide mais profil insuffisant |
| 404 | ressource inexistante (ticker, indicateur) |
| 422 | paramètre mal formé (date non ISO 8601, limit hors bornes...) |
| 429 | trop de requêtes : limite par minute et par clé (`API_LIMITE_PAR_MINUTE`, 120 par défaut) ; voir l'en-tête `Retry-After` |
| 503 | base de données indisponible |

## Pagination
Toutes les listes sont paginées : `limit` (1 à {config.LIMITE_MAX}, défaut {config.LIMITE_DEFAUT})
et `offset` (défaut 0). La réponse donne `total` et `offset_suivant` (null sur la dernière page).
Les dates sont au format ISO 8601 (`AAAA-MM-JJ`).
"""

TAGS = [
    {"name": "Public", "description": "Sans authentification."},
    {"name": "Authentification", "description": "Vérifier sa clé et son profil."},
    {"name": "Référentiels", "description": "Marchés, places, secteurs, indices, pays. Profil `lecteur`."},
    {"name": "Actifs et cours", "description": "Univers d'actifs et cours consolidés. Profil `lecteur`."},
    {"name": "Macroéconomie et sentiment", "description": "Indicateurs FRED/BCE et sentiment GDELT. Profil `lecteur`."},
    {"name": "Dataset et signaux", "description": "Table finale du modèle, signaux, trades simulés. Profil `lecteur`."},
    {"name": "Administration", "description": "Journal des chargements et contrôles qualité. Profil `admin`."},
]

MESSAGES = {
    400: ("Filtre invalide", "Marché inconnu : XX. Valeurs possibles : ENERGIE, EU, US."),
    401: ("Clé d'API absente ou invalide", "Clé d'API absente : en-tête X-API-Key requis."),
    403: ("Profil insuffisant pour cette route",
          "Droits insuffisants : profil « admin » requis, votre clé a le profil « lecteur »."),
    404: ("Ressource introuvable", "Actif introuvable : ZZZ.US."),
    429: ("Limite de débit dépassée (en-tête Retry-After)",
          "Trop de requêtes : 120 par minute au maximum. Réessayer dans 42 s."),
    503: ("Base de données indisponible", "Base de données indisponible. Réessayer plus tard."),
}

EXEMPLE_422 = {"detail": [{"type": "date_from_datetime_parsing", "loc": ["query", "debut"],
                           "msg": "Input should be a valid date or datetime, month value is outside expected range",
                           "input": "2026-13-01"}]}


def erreur(code: int) -> dict:
    """Bloc de documentation d'un seul code d'erreur."""
    description, message = MESSAGES[code]
    return {"model": Erreur, "description": description,
            "content": {"application/json": {"example": {"detail": message}}}}


def exemple_de(schema) -> dict:
    return schema.model_config["json_schema_extra"]["examples"][0]


def page_de(schema, total: int = 1) -> dict:
    """Exemple de réponse paginée construit à partir de l'exemple du schéma."""
    return {"total": total, "limit": config.LIMITE_DEFAUT, "offset": 0,
            "offset_suivant": None, "elements": [exemple_de(schema)]}


def reponses(exemple: dict, *codes: int, message_404: str | None = None) -> dict:
    """Bloc « responses » d'une route : exemple de succès et erreurs possibles."""
    blocs = {200: {"content": {"application/json": {"example": exemple}}}}
    for code in codes:
        description, message = MESSAGES[code]
        if code == 404 and message_404:
            message = message_404
        blocs[code] = {"model": Erreur, "description": description,
                       "content": {"application/json": {"example": {"detail": message}}}}
    blocs[422] = {"model": ErreurValidation, "description": "Paramètre mal formé (validation automatique)",
                  "content": {"application/json": {"example": EXEMPLE_422}}}
    return blocs


# Erreurs communes
LECTEUR = (401, 429, 503)
LECTEUR_FILTRES = (400, 401, 429, 503)
ADMIN = (400, 401, 403, 429, 503)
