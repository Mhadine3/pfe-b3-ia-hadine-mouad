"""Gestion des clés d'API.

    python -m api.cles nouvelle --role lecteur --nom media-redaction
    python -m api.cles nouvelle --role admin --nom developpeur
    python -m api.cles empreinte <cle>        # recalcule l'empreinte d'une clé existante
    python -m api.cles liste                  # profils et noms configurés dans .env

La clé est affichée une seule fois : elle n'est enregistrée nulle part.
Seule son empreinte SHA-256 va dans .env (jamais versionné).
Révoquer une clé = retirer son entrée de .env puis redémarrer l'API.
"""
import argparse
import re
import secrets

from api.securite import VARIABLES, cles_configurees, empreinte


def nouvelle(role: str, nom: str) -> None:
    cle = "pfe_" + secrets.token_urlsafe(32)  # 256 bits aléatoires
    variable = VARIABLES[role]
    print(f"Nouvelle clé, profil {role}, nom {nom}\n")
    print("1. Clé à transmettre au client (affichée une seule fois, à ne pas écrire dans le dépôt) :")
    print(f"   {cle}\n")
    print(f"2. Entrée à ajouter dans .env, dans {variable} (séparer les entrées par des virgules) :")
    print(f"   {variable}={nom}:{empreinte(cle)}\n")
    print("3. Redémarrer l'API, puis tester :")
    print(f'   curl -H "X-API-Key: {cle}" http://127.0.0.1:8000/moi')


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m api.cles", description="Clés d'API")
    sous = parser.add_subparsers(dest="commande", required=True)

    p_nouvelle = sous.add_parser("nouvelle", help="générer une clé et son empreinte")
    p_nouvelle.add_argument("--role", choices=sorted(VARIABLES), required=True)
    p_nouvelle.add_argument("--nom", default="client",
                            help="identifiant technique, non nominatif (ex. media-redaction)")

    p_empreinte = sous.add_parser("empreinte", help="empreinte SHA-256 d'une clé")
    p_empreinte.add_argument("cle")

    sous.add_parser("liste", help="clés configurées (noms et profils, jamais les empreintes)")

    args = parser.parse_args()
    if args.commande == "nouvelle":
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", args.nom):
            parser.error("--nom : minuscules, chiffres, - et _ seulement (pas de nom de personne)")
        nouvelle(args.role, args.nom)
    elif args.commande == "empreinte":
        print(empreinte(args.cle))
    else:
        cles = cles_configurees()
        if not cles:
            print("Aucune clé configurée (API_CLES_LECTEUR, API_CLES_ADMIN dans .env).")
        for _, role, nom in cles:
            print(f"{role:8} {nom}")


if __name__ == "__main__":
    main()
