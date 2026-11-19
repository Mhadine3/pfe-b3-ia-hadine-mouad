"""3. SCRAPING : compositions des indices sur Wikipedia.

S&P 500, CAC 40 et Euro Stoxx 50 -> l'univers d'actifs du projet.
robots.txt est vérifié avant chaque page, une seule requête par page.
Licence du contenu : CC BY-SA 4.0 (attribution à Wikipedia).

Fichier brut produit : wikipedia/<horodatage>_composition.csv
Colonnes : indice, ticker, entreprise, secteur
"""
import io
import urllib.robotparser

import pandas as pd
from bs4 import BeautifulSoup

from .common import UA, Lot, SourceError, get_http, log, session

BASE = "https://en.wikipedia.org"
PAGES = {
    "S&P 500": "/wiki/List_of_S%26P_500_companies",
    "CAC 40": "/wiki/CAC_40",
    "Euro Stoxx 50": "/wiki/EURO_STOXX_50",
}


def _find(cols: list[str], *keys: str) -> str | None:
    """Trouve la colonne dont le nom contient un des mots-clés."""
    for key in keys:
        for c in cols:
            if key.lower() in str(c).lower():
                return c
    return None


def charger_robots(http) -> urllib.robotparser.RobotFileParser:
    # On télécharge robots.txt avec notre User-Agent : urllib utilise celui de Python,
    # que Wikipedia refuse (403), ce qui ferait croire que tout est interdit.
    robots = urllib.robotparser.RobotFileParser()
    robots.parse(get_http(http, f"{BASE}/robots.txt", "robots.txt de Wikipedia").text.splitlines())
    return robots


def extraire_composition(html: str, indice: str) -> pd.DataFrame:
    """Lit le premier tableau 'wikitable' qui contient un ticker et un nom."""
    soup = BeautifulSoup(html, "html.parser")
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
            if out.empty:
                break
            return out
    # Structure de la page modifiée : on le dit au lieu de renvoyer un tableau vide.
    raise SourceError(f"Wikipedia {indice} : zéro élément trouvé (structure de la page modifiée ?)")


def scrape_index(http, robots, indice: str, path: str) -> pd.DataFrame:
    url = BASE + path
    if not robots.can_fetch(UA, url):
        raise SourceError(f"Wikipedia {indice} : robots.txt interdit {url}")
    html = get_http(http, url, f"page Wikipedia {indice}").text
    df = extraire_composition(html, indice)
    log.info("Wikipedia %s : %d valeurs", indice, len(df))
    return df


def collecter(depuis: str | None = None, apercu: bool = False) -> list[Lot]:
    http = session()
    robots = charger_robots(http)
    univers = pd.concat(
        [scrape_index(http, robots, indice, path) for indice, path in PAGES.items()],
        ignore_index=True,
    )
    return [("wikipedia", "composition", univers)]


if __name__ == "__main__":
    for _, _, df in collecter():
        print(df.groupby("indice", sort=False).head(4).to_string(index=False))
