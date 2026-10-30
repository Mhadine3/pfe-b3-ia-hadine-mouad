"""2. FICHIER DE DONNÉES : CSV FRED (Fed de St. Louis) et BCE.

- FRED : VIX, pétrole WTI et Brent, gaz Henry Hub et Europe, taux de la Fed et de la BCE
- BCE  : inflation de la zone euro (HICP, variation annuelle)
Les fichiers sont gardés dans data/raw/ ; l'agrégation les retélécharge à chaque lancement.
"""
from pathlib import Path

import pandas as pd
from .common import N, TIMEOUT, session

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
FRED_SERIES = {
    "VIXCLS": "vix",
    "DCOILWTICO": "petrole_wti",
    "DCOILBRENTEU": "petrole_brent",
    "DHHNGSP": "gaz_henry_hub",
    "PNGASEUUSDM": "gaz_europe",  # mensuelle
    "DFF": "taux_fed",
    "ECBDFR": "taux_bce",
}

BCE_URL = (
    "https://data-api.ecb.europa.eu/service/data/ICP/"
    "M.U2.N.000000.4.ANR?format=csvdata"
)


def _download(url: str, name: str, rafraichir: bool = False) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    if rafraichir or not path.exists():
        r = session().get(url, timeout=TIMEOUT)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def _lire_fred(rafraichir: bool = False) -> pd.DataFrame:
    frames = []
    for series, col in FRED_SERIES.items():
        path = _download(FRED_URL.format(series=series), f"fred_{series}.csv", rafraichir)
        df = pd.read_csv(path)
        date_col = df.columns[0]  # "observation_date" ou "DATE" selon la version
        df = df.rename(columns={date_col: "date", series: col})
        df["date"] = pd.to_datetime(df["date"])
        df[col] = pd.to_numeric(df[col], errors="coerce")  # "." = valeur manquante
        frames.append(df.set_index("date"))
    return pd.concat(frames, axis=1).sort_index().dropna(how="all")


def _lire_bce(rafraichir: bool = False) -> pd.DataFrame:
    path = _download(BCE_URL, "bce_hicp_zone_euro.csv", rafraichir)
    df = pd.read_csv(path)
    return df[["TIME_PERIOD", "OBS_VALUE"]].rename(
        columns={"TIME_PERIOD": "mois", "OBS_VALUE": "inflation_zone_euro_pct"}
    )


def fetch_observations() -> pd.DataFrame:
    """Toutes les séries au format long : indicateur, date, valeur."""
    fred = (
        _lire_fred(rafraichir=True)
        .reset_index()
        .melt(id_vars="date", var_name="indicateur", value_name="valeur")
        .dropna(subset="valeur")  # séries de dates différentes : cases vides sans intérêt
    )
    bce = _lire_bce(rafraichir=True)
    bce = pd.DataFrame(
        {
            "date": pd.to_datetime(bce["mois"]),  # "2026-09" -> 1er du mois
            "indicateur": "inflation_zone_euro",
            "valeur": bce["inflation_zone_euro_pct"],
        }
    )
    return pd.concat([fred, bce], ignore_index=True)


def fetch_fred() -> pd.DataFrame:
    merged = _lire_fred()
    print(f"   FRED : {len(merged):,} dates, {len(FRED_SERIES)} séries")
    return merged.tail(N).reset_index()


def fetch_bce() -> pd.DataFrame:
    df = _lire_bce()
    print(f"   BCE  : {len(df):,} mois d'inflation zone euro")
    return df.tail(N).reset_index(drop=True)


def fetch() -> pd.DataFrame:
    fred = fetch_fred()
    print(fred.to_string(index=False))
    return fetch_bce()


if __name__ == "__main__":
    print(fetch().to_string(index=False))
