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
LIMITE_API = 1000  # l'API tronque silencieusement au-delà (statut "RowLimit")
TAILLE_LOT = 20  # symboles par requête pour les splits et dividendes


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


def _liste(symboles: list[str]) -> str:
    return ", ".join(f"'{s}'" for s in symboles)


def fetch_jour(jour: str, symboles: list[str]) -> pd.DataFrame:
    """Cours d'une journée. Une requête par date : la clé primaire (date, act_symbol)
    répond en quelques secondes, là où une plage longue sur un symbole dépasse le délai."""
    df = query(f"""
        SELECT `date`, act_symbol, `open`, high, low, `close`, volume
        FROM ohlcv
        WHERE `date` = '{jour}' AND act_symbol IN ({_liste(symboles)})
    """)
    if len(df) >= LIMITE_API:
        raise RuntimeError(f"réponse tronquée à {LIMITE_API} lignes pour le {jour}")
    return df


def fetch_evenements(symboles: list[str], depuis: str) -> pd.DataFrame:
    """Splits et dividendes : symbole, date, type (split/dividende), valeur."""
    frames = []
    for i in range(0, len(symboles), TAILLE_LOT):
        lot = _liste(symboles[i : i + TAILLE_LOT])
        splits = query(f"""
            SELECT act_symbol, ex_date, to_factor, for_factor
            FROM `split`
            WHERE act_symbol IN ({lot}) AND ex_date >= '{depuis}'
        """)
        dividendes = query(f"""
            SELECT act_symbol, ex_date, amount
            FROM dividend
            WHERE act_symbol IN ({lot}) AND ex_date >= '{depuis}'
        """)
        if len(splits) >= LIMITE_API or len(dividendes) >= LIMITE_API:
            raise RuntimeError(f"réponse tronquée à {LIMITE_API} lignes (lot {i})")
        if not splits.empty:
            ratio = pd.to_numeric(splits["to_factor"]) / pd.to_numeric(splits["for_factor"])
            frames.append(splits[["act_symbol", "ex_date"]].assign(type="split", valeur=ratio))
        if not dividendes.empty:
            frames.append(
                dividendes[["act_symbol", "ex_date"]].assign(
                    type="dividende", valeur=pd.to_numeric(dividendes["amount"])
                )
            )
    if not frames:
        return pd.DataFrame(columns=["act_symbol", "ex_date", "type", "valeur"])
    return pd.concat(frames, ignore_index=True)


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
