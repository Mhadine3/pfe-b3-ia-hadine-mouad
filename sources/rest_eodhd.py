"""1. SERVICE WEB REST : API EODHD (cours de fin de journée).

Couvre les US (.US), Euronext Paris (.PA) et Xetra (.XETRA).
Doc : https://eodhd.com/financial-apis/api-for-historical-data-and-volumes
Sans clé, le jeton "demo" fonctionne sur quelques tickers (ex. AAPL.US).
"""
import pandas as pd

from .common import N, TIMEOUT, env, session

BASE = "https://eodhd.com/api/eod/{ticker}"


def fetch_historique(ticker: str, depuis: str | None = None) -> pd.DataFrame:
    """Tous les cours d'un ticker, éventuellement à partir d'une date (AAAA-MM-JJ)."""
    params = {"api_token": env("EODHD_API_KEY", "demo"), "fmt": "json", "order": "d"}
    if depuis:
        params["from"] = depuis
    r = session().get(BASE.format(ticker=ticker), params=params, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list):
        raise RuntimeError(f"réponse inattendue de l'API : {str(data)[:200]}")

    df = pd.DataFrame(data)
    df.insert(0, "ticker", ticker)
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
    return df


def fetch(ticker: str | None = None) -> pd.DataFrame:
    ticker = ticker or env("EODHD_TICKER", "AAPL.US")  # ex. TTE.PA, XLE.US
    df = fetch_historique(ticker)
    if df.empty:
        raise RuntimeError(f"aucune donnée renvoyée pour {ticker}")
    print(f"   volume renvoyé : {len(df):,} jours de cotation pour {ticker}")
    return df.sort_values("date", ascending=False).head(N).reset_index(drop=True)


if __name__ == "__main__":
    print(fetch().to_string(index=False))
