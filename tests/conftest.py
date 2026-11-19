"""Configuration commune des tests : lit le .env de la racine avant tout test.

Sans ce fichier, TEST_DATABASE_URL écrit dans .env n'était vu que si
tests/test_api.py était importé en premier (python -m pytest tests/test_chargement.py
ignorait alors la base). Les variables déjà définies dans l'environnement gardent
la priorité sur le .env.
"""
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
