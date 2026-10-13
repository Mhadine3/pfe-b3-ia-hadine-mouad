"""2. FICHIER DE DONNÉES : CSV FRED (Fed de St. Louis) et BCE.

- FRED : VIX, pétrole WTI et Brent, gaz Henry Hub, taux de la Fed
- BCE  : inflation de la zone euro (HICP, variation annuelle)
Les fichiers sont téléchargés une fois puis gardés dans data/raw/.
"""
from pathlib import Path

import pandas as pd
import requests

from .common import HEADERS, N, TIMEOUT

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
FRED_SERIES = {
    "VIXCLS": "vix",
    "DCOILWTICO": "petrole_wti",
    "DCOILBRENTEU": "petrole_brent",
    "DHHNGSP": "gaz_henry_hub",
    "DFF": "taux_fed",
}

BCE_URL = (
    "https://data-api.ecb.europa.eu/service/data/ICP/"
    "M.U2.N.000000.4.ANR?format=csvdata"
)


def _download(url: str, name: str) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    if not path.exists():
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def fetch_fred() -> pd.DataFrame:
    frames = []
    for series, col in FRED_SERIES.items():
        path = _download(FRED_URL.format(series=series), f"fred_{series}.csv")
        df = pd.read_csv(path)
        date_col = df.columns[0]  # "observation_date" ou "DATE" selon la version
        df = df.rename(columns={date_col: "date", series: col})
        df["date"] = pd.to_datetime(df["date"])
        df[col] = pd.to_numeric(df[col], errors="coerce")  # "." = valeur manquante
        frames.append(df.set_index("date"))
    merged = pd.concat(frames, axis=1).sort_index()
    print(f"   FRED : {len(merged):,} dates, {len(FRED_SERIES)} séries")
    return merged.dropna(how="all").tail(N).reset_index()


def fetch_bce() -> pd.DataFrame:
    path = _download(BCE_URL, "bce_hicp_zone_euro.csv")
    df = pd.read_csv(path)
    df = df[["TIME_PERIOD", "OBS_VALUE"]].rename(
        columns={"TIME_PERIOD": "mois", "OBS_VALUE": "inflation_zone_euro_pct"}
    )
    print(f"   BCE  : {len(df):,} mois d'inflation zone euro")
    return df.tail(N).reset_index(drop=True)


def fetch() -> pd.DataFrame:
    fred = fetch_fred()
    print(fred.to_string(index=False))
    return fetch_bce()


if __name__ == "__main__":
    print(fetch().to_string(index=False))
