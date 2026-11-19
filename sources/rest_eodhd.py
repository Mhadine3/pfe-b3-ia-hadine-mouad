"""1. SERVICE WEB REST : API EODHD (cours de fin de journée).

Couvre les US (.US), Euronext Paris (.PA) et Xetra (.XETRA), dont l'énergie.
Doc : https://eodhd.com/financial-apis/api-for-historical-data-and-volumes
Sans clé, le jeton "demo" ne fonctionne que sur quelques tickers (ex. AAPL.US).

Fichier brut produit : eodhd/<horodatage>_eod.csv
Colonnes : ticker, date, open, high, low, close, adjusted_close, volume
"""
import pandas as pd

from .common import Lot, SourceError, env, env_liste, get_http, log, session

BASE = "https://eodhd.com/api/eod/{ticker}"
TICKERS_DEFAUT = "AAPL.US,XOM.US,XLE.US,TTE.PA,MC.PA,SAP.XETRA"
COLONNES = ["ticker", "date", "open", "high", "low", "close", "adjusted_close", "volume"]


def telecharger_ticker(http, token: str, ticker: str, depuis: str) -> pd.DataFrame:
    """Cours quotidiens d'un ticker depuis la date `depuis`."""
    r = get_http(
        http,
        BASE.format(ticker=ticker),
        f"EODHD {ticker}",
        params={"api_token": token, "fmt": "json", "from": depuis, "order": "a"},
    )
    try:
        data = r.json()
    except ValueError:
        raise SourceError(f"EODHD {ticker} : réponse qui n'est pas du JSON") from None
    if not isinstance(data, list) or not data:
        raise SourceError(f"EODHD {ticker} : aucune cotation renvoyée")

    df = pd.DataFrame(data)
    manquantes = set(COLONNES) - {"ticker"} - set(df.columns)
    if manquantes:
        raise SourceError(f"EODHD {ticker} : colonnes absentes {sorted(manquantes)}")
    df.insert(0, "ticker", ticker)
    return df[COLONNES]


def collecter(depuis: str, apercu: bool = False) -> list[Lot]:
    token = env("EODHD_API_KEY", "demo")
    tickers = env_liste("EODHD_TICKERS", TICKERS_DEFAUT)
    if apercu:
        tickers = tickers[:1]

    http = session()
    frames, echecs = [], []
    for ticker in tickers:
        try:
            df = telecharger_ticker(http, token, ticker, depuis)
            log.info("EODHD %s : %d jours de cotation", ticker, len(df))
            frames.append(df)
        except SourceError as exc:
            # Un ticker refusé (ex. jeton demo) n'empêche pas les autres.
            log.error("%s", exc)
            echecs.append(ticker)

    if not frames:
        raise SourceError(f"EODHD : aucun ticker récupéré sur {len(tickers)}")
    if echecs:
        log.warning("EODHD : %d ticker(s) en échec : %s", len(echecs), ", ".join(echecs))
    return [("eodhd", "eod", pd.concat(frames, ignore_index=True))]


if __name__ == "__main__":
    for _, nom, df in collecter("2024-01-01", apercu=True):
        print(nom, df.tail(10).to_string(index=False), sep="\n")
