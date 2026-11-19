"""API REST du projet : point d'entrée.

    uvicorn api.main:app              # production locale
    uvicorn api.main:app --reload     # développement
    Documentation : http://127.0.0.1:8000/docs (fichier exporté : docs/openapi.json)

Mesures de sécurité réunies ici (OWASP API Top 10) :
- mode debug désactivé, erreurs renvoyées sans pile d'appels ;
- en-têtes de sécurité sur chaque réponse ;
- CORS fermé par défaut (API_CORS_ORIGINES pour ouvrir à un site précis), GET seulement ;
- journal d'accès sans clé ni IP complète (api/journal.py).
L'authentification, l'autorisation et la limitation de débit sont dans api/securite.py.
"""
import time

import psycopg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api import base, config, journal
from api.base import BaseNonConfiguree
from api.documentation import DESCRIPTION, TAGS, erreur, exemple_de
from api.routes import admin, donnees, referentiels
from api.schemas import Sante
from api.securite import ip_client, verifier_debit

app = FastAPI(
    title="API des signaux de trading explicables",
    version="1.0.0",
    description=DESCRIPTION,
    openapi_tags=TAGS,
    debug=False,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.origines_cors(),
    allow_methods=["GET"],
    allow_headers=["X-API-Key"],
)

ENTETES_SECURITE = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
# La page /docs charge Swagger UI : elle garde la politique par défaut du navigateur
PAGES_DOCUMENTATION = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def securite_et_journal(request: Request, call_next):
    debut = time.perf_counter()
    try:
        reponse = await call_next(request)
    except Exception:
        # Erreur imprévue : détail dans le journal du serveur, message neutre pour le client
        journal.obtenir_journal().exception("Erreur interne sur %s %s",
                                            request.method, request.url.path)
        reponse = JSONResponse({"detail": "Erreur interne du serveur."}, status_code=500)

    for nom, valeur in ENTETES_SECURITE.items():
        if nom == "Content-Security-Policy" and request.url.path.startswith(PAGES_DOCUMENTATION):
            continue
        reponse.headers[nom] = valeur

    journal.ecrire_acces(
        request.method, request.url.path, reponse.status_code,
        (time.perf_counter() - debut) * 1000,
        getattr(request.state, "profil", "anonyme"),
        getattr(request.state, "nom_cle", "-"),
        ip_client(request),
    )
    return reponse


@app.exception_handler(BaseNonConfiguree)
def base_non_configuree(request: Request, exc: BaseNonConfiguree):
    journal.obtenir_journal().error("DATABASE_URL_API absente du .env")
    return JSONResponse({"detail": "Base de données indisponible. Réessayer plus tard."}, 503)


@app.exception_handler(psycopg.OperationalError)
def base_indisponible(request: Request, exc: psycopg.OperationalError):
    # Le message de psycopg (hôte, utilisateur...) reste dans le journal, pas dans la réponse
    journal.obtenir_journal().error("Base indisponible : %s", str(exc).splitlines()[0] if str(exc) else exc)
    return JSONResponse({"detail": "Base de données indisponible. Réessayer plus tard."}, 503)


@app.get("/sante", response_model=Sante, tags=["Public"],
         summary="État du service",
         description="Route **publique**, sans clé : indique si la base répond et la fraîcheur "
                     "des données. Ne renvoie aucune donnée métier. Code 503 si la base est "
                     "injoignable.",
         responses={200: {"content": {"application/json": {"example": exemple_de(Sante)}}},
                    429: erreur(429),
                    503: {"model": Sante, "description": "Base injoignable",
                          "content": {"application/json": {"example": {
                              "statut": "degrade", "base": "injoignable",
                              "dernier_jour_dataset": None, "dernier_chargement_reussi": None}}}}})
def sante(request: Request):
    verifier_debit("ip:" + ip_client(request))
    try:
        with base.ouvrir() as conn:
            ligne = base.lire(conn, """
                SELECT (SELECT max(jour) FROM dataset_quotidien) AS dernier_jour_dataset,
                       (SELECT max(fin) FROM execution_chargement WHERE statut = 'SUCCES')
                           AS dernier_chargement_reussi""")[0]
        return Sante(statut="ok", base="joignable", **ligne)
    except (BaseNonConfiguree, psycopg.Error) as exc:
        etat = "non_configuree" if isinstance(exc, BaseNonConfiguree) else "injoignable"
        journal.obtenir_journal().error("Santé : base %s", etat)
        return JSONResponse(Sante(statut="degrade", base=etat).model_dump(mode="json"), 503)


app.include_router(referentiels.router)
app.include_router(donnees.router)
app.include_router(admin.router)
