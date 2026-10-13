"""4. BASE DE DONNÉES : DoltHub post-no-preference/stocks (SQL, compatible MySQL).

Base publique externe de cours d'actions US, interrogée en SQL via l'API de DoltHub.
Alternative locale : `dolt clone post-no-preference/stocks` puis `dolt sql -q "..."`.
"""
import pandas as pd
import requests

from .common import HEADERS, N, TIMEOUT, env

API = "https://www.dolthub.com/api/v1alpha1/post-no-preference/stocks/master"


def query(sql: str) -> pd.DataFrame:
    r = requests.get(API, params={"q": sql}, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    if data.get("query_execution_status") not in (None, "Success", "RowLimit"):
        raise RuntimeError(data.get("query_execution_message", data))
    return pd.DataFrame(data.get("rows", []))


def fetch(symbol: str | None = None) -> pd.DataFrame:
    symbol = symbol or env("DOLTHUB_SYMBOL", "XOM")  # ExxonMobil, valeur énergie
    sql = f"""
        SELECT `date`, act_symbol, `open`, high, low, `close`, volume
        FROM ohlcv
        WHERE act_symbol = '{symbol}'
        ORDER BY `date` DESC
        LIMIT {N}
    """
    df = query(sql)
    print(f"   requête SQL sur la table ohlcv, symbole {symbol}")
    return df


if __name__ == "__main__":
    print(fetch().to_string(index=False))
