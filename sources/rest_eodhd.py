"""1. SERVICE WEB REST : API EODHD (cours de fin de journée).

Couvre les US (.US), Euronext Paris (.PA) et Xetra (.XETRA).
Doc : https://eodhd.com/financial-apis/api-for-historical-data-and-volumes
Sans clé, le jeton "demo" fonctionne sur quelques tickers (ex. AAPL.US).
"""
import pandas as pd
import requests

from .common import HEADERS, N, TIMEOUT, env

BASE = "https://eodhd.com/api/eod/{ticker}"


def fetch(ticker: str | None = None) -> pd.DataFrame:
    token = env("EODHD_API_KEY", "demo")
    ticker = ticker or env("EODHD_TICKER", "AAPL.US")  # ex. TTE.PA, XLE.US
    r = requests.get(
        BASE.format(ticker=ticker),
        params={"api_token": token, "fmt": "json", "order": "d"},
        headers=HEADERS,
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list) or not data:
        raise RuntimeError(f"réponse inattendue de l'API : {str(data)[:200]}")

    df = pd.DataFrame(data)
    df.insert(0, "ticker", ticker)
    df["date"] = pd.to_datetime(df["date"])
    print(f"   volume renvoyé : {len(df):,} jours de cotation pour {ticker}")
    return df.sort_values("date", ascending=False).head(N).reset_index(drop=True)


if __name__ == "__main__":
    print(fetch().to_string(index=False))
