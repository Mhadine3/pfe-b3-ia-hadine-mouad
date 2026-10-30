"""3. SCRAPING : compositions des indices sur Wikipedia.

S&P 500, CAC 40 et Euro Stoxx 50 -> l'univers d'actifs du projet.
robots.txt est vérifié avant chaque page, une seule requête par page.
Licence du contenu : CC BY-SA 4.0 (attribution à Wikipedia).
"""
import io
import urllib.robotparser

import pandas as pd
from bs4 import BeautifulSoup

from .common import N, TIMEOUT, UA, session

BASE = "https://en.wikipedia.org"
PAGES = {
    "S&P 500": "/wiki/List_of_S%26P_500_companies",
    "CAC 40": "/wiki/CAC_40",
    "Euro Stoxx 50": "/wiki/EURO_STOXX_50",
}

_robots = urllib.robotparser.RobotFileParser()


def _find(cols: list[str], *keys: str) -> str | None:
    """Trouve la colonne dont le nom contient un des mots-clés."""
    for key in keys:
        for c in cols:
            if key.lower() in str(c).lower():
                return c
    return None


def scrape_index(indice: str, path: str) -> pd.DataFrame:
    url = BASE + path
    if not _robots.can_fetch(UA, url):
        raise PermissionError(f"robots.txt interdit {url}")

    r = _http.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    # On garde le premier tableau "wikitable" qui contient un ticker et un nom.
    for table in soup.select("table.wikitable"):
        df = pd.read_html(io.StringIO(str(table)))[0]
        cols = [str(c) for c in df.columns]
        df.columns = cols
        ticker = _find(cols, "symbol", "ticker")
        nom = _find(cols, "security", "company", "name")
        if ticker and nom:
            secteur = _find(cols, "gics sector", "sector", "industry")
            out = pd.DataFrame(
                {
                    "indice": indice,
                    "ticker": df[ticker].astype(str),
                    "entreprise": df[nom].astype(str),
                    "secteur": df[secteur].astype(str) if secteur else None,
                }
            )
            print(f"   {indice} : {len(out)} valeurs")
            return out
    raise RuntimeError(f"aucun tableau de composition trouvé sur {url}")


_http = session()


def _load_robots() -> None:
    # On télécharge robots.txt avec notre User-Agent : urllib utilise celui de Python,
    # que Wikipedia refuse (403), ce qui ferait croire que tout est interdit.
    r = _http.get(f"{BASE}/robots.txt", timeout=TIMEOUT)
    r.raise_for_status()
    _robots.parse(r.text.splitlines())


def fetch_univers() -> pd.DataFrame:
    """Composition complète des 3 indices."""
    _load_robots()
    return pd.concat(
        [scrape_index(indice, path) for indice, path in PAGES.items()],
        ignore_index=True,
    )


def fetch() -> pd.DataFrame:
    univers = fetch_univers()
    print(f"   univers total : {len(univers)} lignes")
    # 10 lignes réparties sur les 3 indices pour l'affichage
    return univers.groupby("indice", sort=False).head(4).head(N).reset_index(drop=True)


if __name__ == "__main__":
    print(fetch().to_string(index=False))
