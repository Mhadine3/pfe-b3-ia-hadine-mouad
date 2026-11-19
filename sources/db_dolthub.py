"""4. BASE DE DONNÉES : DoltHub post-no-preference/stocks (SQL, compatible MySQL).

Base publique externe de cours d'actions US, interrogée en SQL via l'API de DoltHub.
Alternative locale : `dolt clone post-no-preference/stocks` puis `dolt sql -q "..."`.

La requête est dans sql/dolthub_ohlcv.sql. Elle est lancée par paquets
(un symbole et une année par appel) : une requête trop large dépasse le délai
du serveur DoltHub ou la limite de lignes renvoyées par l'API.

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


def preparer_sql(modele: str, symbole: str, debut: date, fin: date) -> str:
    """Remplit la requête après validation des paramètres (pas d'injection SQL).

    L'API DoltHub reçoit une chaîne SQL, sans paramètres liés : on n'accepte
    donc qu'un symbole au format strict et de vraies dates.
    """
    if not SYMBOLE_VALIDE.match(symbole):
        raise SourceError(f"DoltHub : symbole refusé {symbole!r}")
    sql = modele.format(symbole=symbole, debut=debut.isoformat(), fin=fin.isoformat())
    # On retire les commentaires pour envoyer une requête courte dans l'URL.
    lignes = [ligne for ligne in sql.splitlines() if not ligne.strip().startswith("--")]
    return " ".join(" ".join(lignes).split())


def executer(sql: str, http=None) -> pd.DataFrame:
    """Envoie une requête SQL à DoltHub et renvoie les lignes."""
    http = http or session()
    entetes = {}
    jeton = env("DOLTHUB_TOKEN")  # facultatif : la base est publique
    if jeton:
        entetes["authorization"] = f"token {jeton}"

    for essai in range(1, ESSAIS + 1):
        r = get_http(http, API, "DoltHub", params={"q": sql}, headers=entetes)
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
        if "deadline" in message and essai < ESSAIS:
            log.warning("DoltHub : délai dépassé côté serveur, nouvel essai (%d/%d)", essai + 1, ESSAIS)
            time.sleep(5 * essai)
            continue
        raise SourceError(f"DoltHub : requête refusée ({message})")
    raise SourceError("DoltHub n'a pas répondu après plusieurs essais")


def paquets(debut: date, fin: date) -> list[tuple[date, date]]:
    """Découpe [debut, fin[ en tranches d'un an au plus."""
    tranches = []
    while debut < fin:
        suivant = min(date(debut.year + 1, 1, 1), fin)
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
    for symbole in symboles:
        nb = 0
        for d, f in paquets(debut, fin):
            df = executer(preparer_sql(modele, symbole, d, f), http)
            nb += len(df)
            frames.append(df)
        log.info("DoltHub %s : %d lignes", symbole, nb)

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
