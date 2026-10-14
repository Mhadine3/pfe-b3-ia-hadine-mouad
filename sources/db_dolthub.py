"""4. BASE DE DONNÉES : DoltHub post-no-preference/stocks (SQL, compatible MySQL).

Base publique externe de cours d'actions US, interrogée en SQL via l'API de DoltHub.
Alternative locale : `dolt clone post-no-preference/stocks` puis `dolt sql -q "..."`.
"""
import time
from datetime import date, timedelta

import pandas as pd

from .common import N, TIMEOUT, env, session

API = "https://www.dolthub.com/api/v1alpha1/post-no-preference/stocks/master"
ESSAIS = 4  # le serveur DoltHub coupe parfois une requête trop lente : on réessaie


def query(sql: str) -> pd.DataFrame:
    http = session()
    for essai in range(1, ESSAIS + 1):
        r = http.get(API, params={"q": sql}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        statut = data.get("query_execution_status")
        if statut in (None, "Success", "RowLimit"):
            return pd.DataFrame(data.get("rows", []))
        message = data.get("query_execution_message", str(data))
        # "context deadline exceeded" = délai dépassé côté serveur, souvent passager
        if "deadline" in message and essai < ESSAIS:
            print(f"   délai dépassé côté DoltHub, nouvel essai ({essai + 1}/{ESSAIS})...")
            time.sleep(5 * essai)
            continue
        raise RuntimeError(message)
    raise RuntimeError("DoltHub n'a pas répondu après plusieurs essais")


def fetch(symbol: str | None = None) -> pd.DataFrame:
    symbol = symbol or env("DOLTHUB_SYMBOL", "XOM")  # ExxonMobil, valeur énergie
    depuis = (date.today() - timedelta(days=30)).isoformat()
    # Date écrite en dur (pas de fonction SQL) : le moteur peut utiliser la clé
    # primaire (date, act_symbol) et ne lit qu'une petite plage de la table.
    sql = f"""
        SELECT `date`, act_symbol, `open`, high, low, `close`, volume
        FROM ohlcv
        WHERE `date` >= '{depuis}'
          AND act_symbol = '{symbol}'
        ORDER BY `date` DESC
        LIMIT {N}
    """
    df = query(sql)
    print(f"   requête SQL sur la table ohlcv, symbole {symbol}, depuis le {depuis}")
    return df


if __name__ == "__main__":
    print(fetch().to_string(index=False))
