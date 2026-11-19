"""Exporte la documentation OpenAPI dans docs/openapi.json.

    python -m api.exporter_openapi

Pas besoin de base ni de serveur lancé : le document est produit par FastAPI
à partir du code (routes, schémas, exemples, sécurité).
"""
import json

from api.config import RACINE
from api.main import app

FICHIER = RACINE / "docs" / "openapi.json"


def document() -> str:
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    FICHIER.write_text(document(), encoding="utf-8")
    print(f"Documentation OpenAPI écrite dans {FICHIER.relative_to(RACINE)} "
          f"({len(app.openapi()['paths'])} routes)")
