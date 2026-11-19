"""4. BASE DE DONNÉES : DoltHub post-no-preference/stocks (SQL, compatible MySQL).

Base publique externe de cours d'actions US, interrogée en SQL via l'API de DoltHub.
Alternative locale : `dolt clone post-no-preference/stocks` puis `dolt sql -q "..."`.

La requête est dans sql/dolthub_ohlcv.sql. Elle est lancée par paquets
(un mois et au plus 20 symboles par appel).

Mesuré le 19/11/2026 sur l'API DoltHub : le moteur Dolt est très lent sur une
plage de dates (`date >= ... AND date < ...` : 40 s pour une semaine d'un seul
symbole, délai dépassé au-delà) mais très rapide sur des clés exactes de la clé
primaire (date, act_symbol) : 0,4 s pour un jour. On envoie donc la liste des
jours ouvrés du mois (`date IN (...)`) avec la liste des symboles : le moteur
fait des recherches directes dans la clé (5 s pour un mois et 7 symboles).

Fichier brut produit : dolthub/<horodatage>_ohlcv.csv
Colonnes : date, act_symbol, open, high, low, close, volume
"""
import re
import time
from datetime import date, timedelta

import pandas as pd

from .common import Lot, SourceError, env, env_liste, get_http, lire_sql, log, session

API = "https://www.dolthub.com/api/v1alpha1/post-no-preference/stocks/master"
ESSAIS = 4  # le serveur DoltHub coupe parfois une requête trop lente : on réessaie
SYMBOLES_DEFAUT = "AAPL,MSFT,JPM,XOM,CVX,COP,SLB"
COLONNES = ["date", "act_symbol", "open", "high", "low", "close", "volume"]
SYMBOLE_VALIDE = re.compile(r"^[A-Z0-9.\-]{1,12}$")


SYMBOLES_PAR_APPEL = 20  # 20 symboles x ~23 jours de bourse : loin de la limite de lignes


def preparer_sql(modele: str, symboles: str | list[str], debut: date, fin: date) -> str:
    """Remplit la requête après validation des paramètres (pas d'injection SQL).

    L'API DoltHub reçoit une chaîne SQL, sans paramètres liés : on n'accepte
    donc que des symboles au format strict et de vraies dates.
    """
    if isinstance(symboles, str):
        symboles = [symboles]
    for symbole in symboles:
        if not SYMBOLE_VALIDE.match(symbole):
            raise SourceError(f"DoltHub : symbole refusé {symbole!r}")
    liste = ", ".join(f"'{s}'" for s in symboles)
    jours = ", ".join(f"'{j.isoformat()}'" for j in jours_ouvres(debut, fin))
    sql = modele.format(symboles=liste, jours=jours)
    # On retire les commentaires pour envoyer une requête courte dans l'URL.
    lignes = [ligne for ligne in sql.splitlines() if not ligne.strip().startswith("--")]
    return " ".join(" ".join(lignes).split())


def executer(sql: str, http=None, essais: int = ESSAIS, delai: float | None = None) -> pd.DataFrame:
    """Envoie une requête SQL à DoltHub et renvoie les lignes."""
    http = http or session()
    entetes = {}
    jeton = env("DOLTHUB_TOKEN")  # facultatif : la base est publique
    if jeton:
        entetes["authorization"] = f"token {jeton}"

    for essai in range(1, essais + 1):
        options = {"timeout": (10, delai)} if delai else {}
        r = get_http(http, API, "DoltHub", params={"q": sql}, headers=entetes, **options)
        try:
            data = r.json()
        except ValueError:
            raise SourceError("DoltHub : réponse qui n'est pas du JSON") from None
        statut = data.get("query_execution_status")
        if statut in (None, "Success"):
            return pd.DataFrame(data.get("rows", []))
        if statut == "RowLimit":
            raise SourceError("DoltHub : résultat tronqué par l'API, réduire la taille des paquets")
        message = data.get("query_execution_message", str(data))[:300]
        # "context deadline exceeded" = délai dépassé côté serveur, souvent passager
        if "deadline" in message and essai < essais:
            log.warning("DoltHub : délai dépassé côté serveur, nouvel essai (%d/%d)", essai + 1, essais)
            time.sleep(5 * essai)
            continue
        raise SourceError(f"DoltHub : requête refusée ({message})")
    raise SourceError("DoltHub n'a pas répondu après plusieurs essais")


def jours_ouvres(debut: date, fin: date) -> list[date]:
    """Jours du lundi au vendredi dans [debut, fin[ (les jours fériés ne renvoient rien)."""
    jours, jour = [], debut
    while jour < fin:
        if jour.weekday() < 5:
            jours.append(jour)
        jour += timedelta(days=1)
    return jours


def mois_suivant(jour: date) -> date:
    return date(jour.year + 1, 1, 1) if jour.month == 12 else date(jour.year, jour.month + 1, 1)


def paquets(debut: date, fin: date) -> list[tuple[date, date]]:
    """Découpe [debut, fin[ en tranches d'un mois civil au plus."""
    tranches = []
    while debut < fin:
        suivant = min(mois_suivant(debut), fin)
        tranches.append((debut, suivant))
        debut = suivant
    return tranches


def collecter(depuis: str, apercu: bool = False) -> list[Lot]:
    modele = lire_sql("dolthub_ohlcv.sql")
    symboles = env_liste("DOLTHUB_SYMBOLES", SYMBOLES_DEFAUT)
    fin = date.today() + timedelta(days=1)
    debut = date.fromisoformat(depuis)
    if apercu:
        symboles, debut = symboles[:1], date.today() - timedelta(days=30)

    http = session()
    frames = []
    groupes = [symboles[i:i + SYMBOLES_PAR_APPEL] for i in range(0, len(symboles), SYMBOLES_PAR_APPEL)]
    tranches = paquets(debut, fin)
    for groupe in groupes:
        for d, f in tranches:
            frames.append(executer(preparer_sql(modele, groupe, d, f), http))
    log.info("DoltHub : %d appels (%d mois x %d groupe(s) de symboles)",
             len(tranches) * len(groupes), len(tranches), len(groupes))

    resultat = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if resultat.empty:
        raise SourceError("DoltHub : aucune ligne renvoyée sur la période")
    manquantes = set(COLONNES) - set(resultat.columns)
    if manquantes:
        raise SourceError(f"DoltHub : colonnes absentes {sorted(manquantes)}")
    return [("dolthub", "ohlcv", resultat[COLONNES])]


if __name__ == "__main__":
    for _, _, df in collecter("2024-01-01", apercu=True):
        print(df.tail(10).to_string(index=False))
