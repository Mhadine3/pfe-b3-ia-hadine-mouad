"""
Script d'agrégation - PFE B3 Data & IA, ECE Lyon (HADINE Mouad)
Système de signaux de trading explicables par IA

Réunit les 5 sources dans la base PostgreSQL : extraction complète, nettoyage,
harmonisation, chargement, puis construction de la table finale dataset_quotidien.
Relançable sans risque : seules les données manquantes sont demandées et aucune
ligne n'est dupliquée. Une source en panne ne bloque pas les autres.

Usage :
    python aggregate.py                          # toutes les étapes
    python aggregate.py univers macro            # seulement certaines
    python aggregate.py --depuis 2024-01-01      # autre profondeur d'historique
Étapes : univers, macro, dolthub, eodhd, gdelt, dataset
"""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pandas as pd
import requests

from aggregation import chargement as ch
from aggregation import regles
from sources import bigdata_gdelt, db_dolthub, fichier_fred_bce, rest_eodhd, scraping_wikipedia
from sources.common import env

DEPUIS_DEFAUT = "2021-01-01"
JOURS_PAR_LOT = 20  # DoltHub : écriture en base tous les 20 jours, pour pouvoir reprendre
REQUETES_PARALLELES = 4  # DoltHub : environ 13 s par journée, service gratuit à ménager
RELECTURE_GDELT = 3  # jours relus : GDELT complète les journées récentes


def etape_univers(conn, depuis: str) -> str:
    with ch.journal(conn, "univers", "wikipedia") as bilan:
        brut = scraping_wikipedia.fetch_univers()
        bilan.lus = len(brut)
        actifs, compositions, rejets = regles.construire_univers(brut)
        bilan.ajouter_rejets(rejets)
        bilan.ecrits = ch.charger_univers(conn, actifs, compositions, date.today())
    return bilan.statut


def etape_macro(conn, depuis: str) -> str:
    with ch.journal(conn, "macro", "fred") as bilan:
        brut = fichier_fred_bce.fetch_observations()
        bilan.lus = len(brut)
        propre, rejets = regles.nettoyer_observations(brut)
        bilan.ajouter_rejets(rejets)
        bilan.ecrits = ch.charger_observations(conn, propre)
    return bilan.statut


def _jours_manquants(conn, depuis: str) -> list[str]:
    """Jours ouvrés sans cours DoltHub. Les jours fériés sont simplement redemandés."""
    deja = ch.lire(
        conn,
        """
        SELECT DISTINCT date_cours
        FROM cours_quotidien JOIN source USING (source_id)
        WHERE code = 'dolthub' AND date_cours >= %s
        """,
        (depuis,),
    )
    presents = set(deja["date_cours"]) if not deja.empty else set()
    jours = pd.bdate_range(depuis, date.today())
    return [j.date().isoformat() for j in jours if j.date() not in presents]


def _recalculer_ajustements(conn) -> int:
    """Une nouvelle opération sur titres change tout l'historique ajusté : on recalcule tout."""
    cours = ch.lire(
        conn,
        """
        SELECT actif_id, date_cours AS date, cloture::float8 AS cloture, volume
        FROM cours_quotidien JOIN source USING (source_id)
        WHERE code = 'dolthub'
        """,
    )
    if cours.empty:
        return 0
    evenements = ch.lire(
        conn,
        """
        SELECT actif_id, date_effet AS date, type_evenement AS type, valeur::float8 AS valeur
        FROM evenement_titre
        """,
    )
    cours["date"] = pd.to_datetime(cours["date"])
    evenements["date"] = pd.to_datetime(evenements["date"])
    groupes = dict(tuple(evenements.groupby("actif_id")))
    vide = evenements.iloc[0:0]
    series = [
        regles.ajuster_serie(serie, groupes.get(actif_id, vide)).assign(actif_id=actif_id)
        for actif_id, serie in cours.groupby("actif_id")
    ]
    return ch.mettre_a_jour_ajustements(conn, pd.concat(series, ignore_index=True))


def etape_dolthub(conn, depuis: str) -> str:
    with ch.journal(conn, "dolthub", "dolthub") as bilan:
        actifs = ch.lire(
            conn, "SELECT ticker, symbole_dolthub FROM actif WHERE symbole_dolthub IS NOT NULL"
        )
        if actifs.empty:
            raise RuntimeError("aucun actif US en base : lancer d'abord l'étape univers")
        vers_ticker = dict(zip(actifs["symbole_dolthub"], actifs["ticker"]))
        symboles = sorted(vers_ticker)

        jours = _jours_manquants(conn, depuis)
        print(f"   {len(jours)} jours à demander, {len(symboles)} symboles")

        def demander(jour: str) -> pd.DataFrame | Exception:
            try:
                return db_dolthub.fetch_jour(jour, symboles)
            except (RuntimeError, requests.RequestException) as e:
                return e

        with ThreadPoolExecutor(max_workers=REQUETES_PARALLELES) as pool:
            for debut_lot in range(0, len(jours), JOURS_PAR_LOT):
                lot = jours[debut_lot : debut_lot + JOURS_PAR_LOT]
                resultats = list(pool.map(demander, lot))
                erreurs = [r for r in resultats if isinstance(r, Exception)]
                tampon = [r for r in resultats if isinstance(r, pd.DataFrame) and not r.empty]
                if tampon:
                    _ecrire_lot_dolthub(conn, tampon, vers_ticker, bilan)
                print(f"   {debut_lot + len(lot)}/{len(jours)} jours traités")
                if erreurs:
                    bilan.statut = "partiel"
                    bilan.message = (
                        f"{len(erreurs)} jours en erreur dans le dernier lot, "
                        f"à relancer : {ch.masquer(str(erreurs[-1]))[:300]}"
                    )
                    if len(erreurs) == len(lot):
                        break  # DoltHub indisponible : inutile d'insister

        evenements = db_dolthub.fetch_evenements(symboles, depuis)
        evenements = evenements.rename(columns={"act_symbol": "symbole", "ex_date": "date"})
        evenements["date"] = pd.to_datetime(evenements["date"])
        ch.charger_evenements(conn, evenements)
        print(f"   {len(evenements):,} splits et dividendes")
        ajustes = _recalculer_ajustements(conn)
        print(f"   {ajustes:,} cours ajustés")
    return bilan.statut


def _ecrire_lot_dolthub(conn, tampon: list, vers_ticker: dict, bilan: ch.Bilan) -> None:
    brut = pd.concat(tampon, ignore_index=True).rename(
        columns={"open": "ouverture", "high": "haut", "low": "bas", "close": "cloture"}
    )
    brut["ticker"] = brut["act_symbol"].map(vers_ticker)
    bilan.lus += len(brut)
    propre, rejets = regles.nettoyer_cours(brut, pd.Timestamp(date.today()))
    bilan.ajouter_rejets(rejets)
    # ajustement calculé juste après, une fois les splits et dividendes chargés
    propre = propre.assign(cloture_ajustee=None, volume_ajuste=None)
    bilan.ecrits += ch.charger_cours(conn, propre, "dolthub")


def etape_eodhd(conn, depuis: str) -> str:
    """Europe en priorité : les valeurs US viennent de DoltHub, sans quota d'appels.

    L'historique est redemandé en entier : le fournisseur recalcule adjusted_close
    à chaque dividende, et un appel coûte pareil quel que soit le nombre de lignes.
    """
    with ch.journal(conn, "eodhd", "eodhd") as bilan:
        if env("EODHD_API_KEY", "demo") == "demo":
            tickers = ["AAPL.US"]
            bilan.statut = "partiel"
            bilan.message = "pas de clé EODHD_API_KEY : seul AAPL.US est accessible (jeton demo)"
        else:
            suivi = ch.lire(
                conn,
                """
                SELECT a.ticker, MAX(c.date_cours) AS derniere
                FROM actif a
                LEFT JOIN cours_quotidien c
                       ON c.actif_id = a.actif_id
                      AND c.source_id = (SELECT source_id FROM source WHERE code = 'eodhd')
                WHERE a.bourse <> 'US'
                GROUP BY a.ticker
                ORDER BY MAX(c.date_cours) ASC NULLS FIRST, a.ticker
                """,
            )
            dernier_ouvre = pd.bdate_range(end=date.today() - timedelta(days=1), periods=1)[0].date()
            a_jour = suivi["derniere"].map(lambda d: pd.notna(d) and d >= dernier_ouvre)
            tickers = suivi.loc[~a_jour, "ticker"].tolist()
            print(f"   {len(tickers)} tickers à demander ({int(a_jour.sum())} déjà à jour)")

        for n, ticker in enumerate(tickers, 1):
            try:
                brut = rest_eodhd.fetch_historique(ticker, depuis)
            except requests.HTTPError as e:
                if e.response.status_code == 404:
                    bilan.statut = "partiel"
                    bilan.message = f"ticker inconnu d'EODHD : {ticker}"
                    continue
                if e.response.status_code in (402, 403, 429):
                    bilan.statut = "partiel"
                    bilan.message = (
                        f"quota ou accès EODHD refusé (HTTP {e.response.status_code}) : "
                        f"{n - 1}/{len(tickers)} tickers chargés, relancer pour la suite"
                    )
                    break
                raise
            except requests.exceptions.RetryError:
                bilan.statut = "partiel"
                bilan.message = f"quota EODHD atteint : {n - 1}/{len(tickers)} tickers chargés"
                break
            if brut.empty:
                continue
            brut = brut.rename(
                columns={"open": "ouverture", "high": "haut", "low": "bas", "close": "cloture",
                         "adjusted_close": "cloture_ajustee"}
            )
            bilan.lus += len(brut)
            propre, rejets = regles.nettoyer_cours(brut, pd.Timestamp(date.today()))
            bilan.ajouter_rejets(rejets)
            # EODHD livre un volume déjà ajusté des splits
            propre = propre.assign(volume_ajuste=propre["volume"])
            bilan.ecrits += ch.charger_cours(conn, propre, "eodhd")
    return bilan.statut


def etape_gdelt(conn, depuis: str) -> str:
    with ch.journal(conn, "gdelt", "gdelt") as bilan:
        dernier = conn.execute("SELECT MAX(date_sentiment) FROM sentiment_quotidien").fetchone()[0]
        debut = date.fromisoformat(depuis)
        if dernier:
            debut = max(debut, dernier - timedelta(days=RELECTURE_GDELT))
        print(f"   du {debut} à aujourd'hui")
        brut = bigdata_gdelt.fetch_sentiment(debut.isoformat(), date.today().isoformat())
        bilan.lus = len(brut)
        propre, rejets = regles.nettoyer_sentiment(brut, set(bigdata_gdelt.PAYS))
        bilan.ajouter_rejets(rejets)
        bilan.ecrits = ch.charger_sentiment(conn, propre)
    return bilan.statut


def etape_dataset(conn, depuis: str) -> str:
    with ch.journal(conn, "dataset") as bilan:
        conn.execute("REFRESH MATERIALIZED VIEW dataset_quotidien")
        bilan.ecrits = conn.execute("SELECT COUNT(*) FROM dataset_quotidien").fetchone()[0]
    return bilan.statut


ETAPES = {
    "univers": etape_univers,
    "macro": etape_macro,
    "dolthub": etape_dolthub,
    "eodhd": etape_eodhd,
    "gdelt": etape_gdelt,
    "dataset": etape_dataset,
}


def afficher_bilan(conn) -> None:
    print(f"\n{'=' * 70}\nContenu de la base\n{'=' * 70}")
    for table in ("actif", "composition_indice", "cours_quotidien", "evenement_titre",
                  "observation_indicateur", "sentiment_quotidien"):
        n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table:<26}{n:>12,}")
    if conn.execute("SELECT ispopulated FROM pg_matviews WHERE matviewname = 'dataset_quotidien'").fetchone()[0]:
        n = conn.execute("SELECT COUNT(*) FROM dataset_quotidien").fetchone()[0]
        print(f"{'dataset_quotidien':<26}{n:>12,}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Agrège les 5 sources dans PostgreSQL.")
    parser.add_argument("etapes", nargs="*", help=f"parmi : {', '.join(ETAPES)}")
    parser.add_argument("--depuis", default=DEPUIS_DEFAUT, type=date.fromisoformat,
                        help=f"début de l'historique (défaut {DEPUIS_DEFAUT})")
    args = parser.parse_args()

    inconnues = [e for e in args.etapes if e not in ETAPES]
    if inconnues:
        print(f"Étape(s) inconnue(s) : {inconnues}. Choix possibles : {list(ETAPES)}")
        return 2

    choix = args.etapes or list(ETAPES)
    with ch.connecter() as conn:
        ch.appliquer_schema(conn)
        statuts = {e: ETAPES[e](conn, args.depuis.isoformat()) for e in choix}
        afficher_bilan(conn)

    print(f"\nRésultat : {statuts}")
    return 0 if all(s == "ok" for s in statuts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
