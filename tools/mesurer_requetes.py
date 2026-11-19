"""Mesure avant/après des deux requêtes documentées (C2).

Écrit les chiffres mesurés dans docs/mesures_requetes.md (le fichier est
régénéré à chaque lancement). Rien n'est inventé : si une mesure échoue
(réseau, identifiants), le fichier le dit.

  DoltHub  : durée et lignes de la version naïve (SELECT * et fonction YEAR()
             sur la date) contre la version optimisée de sql/dolthub_ohlcv.sql,
             plus le plan d'exécution (EXPLAIN) de chacune.
  BigQuery : octets scannés en dry run (gratuit) de SELECT * sans partition,
             de SELECT * avec LIMIT 10, de la requête sans filtre de partition (C)
             et de la requête optimisée de sql/gdelt_sentiment_quotidien.sql (D) ;
             C et D ne diffèrent que par le filtre _PARTITIONTIME : l'écart entre
             les deux est la preuve de l'élagage des partitions ;
             puis exécution de la requête optimisée (sous le seuil GDELT_MAX_GO).

Usage :
    python tools/mesurer_requetes.py               # les deux
    python tools/mesurer_requetes.py --sans-gdelt  # DoltHub seulement
    python tools/mesurer_requetes.py --sans-execution  # GDELT en dry run seulement
"""
import argparse
import statistics
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from sources import bigdata_gdelt, db_dolthub  # noqa: E402
from sources.common import env, env_liste, lire_sql  # noqa: E402

SORTIE = RACINE / "docs" / "mesures_requetes.md"
REPETITIONS = 3  # durée retenue = médiane de 3 essais
SYMBOLE = "XOM"
SEMAINE = (date(2024, 6, 3), date(2024, 6, 8))  # une semaine : au-delà, la plage dépasse le délai de DoltHub
DELAI_HTTP = 75  # s : au-delà, on note « délai dépassé » au lieu d'attendre


def chronometrer(fonction):
    debut = time.perf_counter()
    resultat = fonction()
    return resultat, time.perf_counter() - debut


# --- DoltHub ----------------------------------------------------------------

def requetes_dolthub() -> dict[str, str]:
    debut, fin = SEMAINE
    naive = (
        f"SELECT * FROM ohlcv WHERE DATE_FORMAT(`date`, '%Y-%m-%d') >= '{debut}' "
        f"AND DATE_FORMAT(`date`, '%Y-%m-%d') < '{fin}' AND act_symbol = '{SYMBOLE}' "
        "ORDER BY `date`"
    )
    plage = (
        "SELECT `date`, act_symbol, `open`, high, low, `close`, volume FROM ohlcv "
        f"WHERE `date` >= '{debut}' AND `date` < '{fin}' "
        f"AND act_symbol = '{SYMBOLE}' ORDER BY `date`"
    )
    optimisee = db_dolthub.preparer_sql(lire_sql("dolthub_ohlcv.sql"), SYMBOLE, debut, fin)
    return {
        "A. SELECT *, fonction sur la date": naive,
        "B. Plage de dates (>= et <) sur la clé": plage,
        "C. sql/dolthub_ohlcv.sql (dates exactes, IN)": optimisee,
    }


def mesurer_dolthub() -> list[str]:
    lignes = [
        "## DoltHub (SQL, table `ohlcv`)",
        "",
        f"Cas mesuré : symbole {SYMBOLE}, semaine du {SEMAINE[0]} au {SEMAINE[1]} (exclu). "
        f"Durée = médiane de {REPETITIONS} appels pour C, un seul appel pour A et B "
        f"(arrêt au bout de {DELAI_HTTP} s), réseau compris.",
        "",
        "| Version | Durée médiane (s) | Lignes | Colonnes |",
        "|---|---|---|---|",
    ]
    plans = []
    # Session sans nouvel essai automatique et délai court : une requête lente
    # est notée « délai dépassé » au lieu de bloquer la mesure pendant des minutes.
    import requests
    from sources.common import HEADERS

    http = requests.Session()
    http.headers.update(HEADERS)
    for titre, sql in requetes_dolthub().items():
        try:
            durees, df = [], None
            # Les versions lentes ne sont lancées qu'une fois, sans nouvel essai :
            # un délai dépassé est en soi le résultat de la mesure.
            repetitions = REPETITIONS if titre.startswith("C.") else 1
            for _ in range(repetitions):
                df, duree = chronometrer(lambda: db_dolthub.executer(sql, http, essais=1, delai=DELAI_HTTP))
                durees.append(duree)
            lignes.append(f"| {titre} | {statistics.median(durees):.2f} | {len(df)} | {df.shape[1]} |")
        except Exception as exc:
            lignes.append(f"| {titre} | non mesuré : {type(exc).__name__}: {str(exc)[:120]} | | |")
        try:
            plan = db_dolthub.executer("EXPLAIN " + sql, http, essais=1, delai=DELAI_HTTP)
            texte = "\n".join(" | ".join(str(v) for v in ligne.values()) for ligne in plan.to_dict("records"))
        except Exception as exc:
            texte = f"non mesuré : {type(exc).__name__}: {str(exc)[:120]}"
        plans += [f"**{titre}**", "", "```sql", sql, "```", "", "Plan (EXPLAIN) :", "", "```", texte, "```", ""]
    return lignes + ["", "### Requêtes et plans d'exécution", ""] + plans


# --- BigQuery / GDELT --------------------------------------------------------

def requetes_gdelt(debut: date) -> dict[str, str]:
    """Les 4 versions comparées. C et D ne diffèrent que par le filtre de partition."""
    optimisee = bigdata_gdelt.preparer_sql(lire_sql("gdelt_sentiment_quotidien.sql"), debut)
    filtre_partition = f"WHERE _PARTITIONTIME >= TIMESTAMP('{debut.isoformat()}')\n  AND "
    assert filtre_partition in optimisee, "filtre de partition introuvable dans le .sql"
    sans_partition = optimisee.replace(filtre_partition, "WHERE ")
    table = f"`{bigdata_gdelt.TABLE}`"
    return {
        "A. SELECT * sans filtre": f"SELECT * FROM {table}",
        "B. SELECT * avec LIMIT 10": f"SELECT * FROM {table} LIMIT 10",
        "C. Colonnes utiles et agrégation, sans filtre de partition": sans_partition,
        "D. Requête optimisée (sql/gdelt_sentiment_quotidien.sql)": optimisee,
    }


def mesurer_gdelt(jours: int, executer: bool) -> list[str]:
    debut = date.today() - timedelta(days=jours)
    pays = env_liste("GDELT_PAYS", bigdata_gdelt.PAYS_DEFAUT)
    max_go = float(env("GDELT_MAX_GO", "10"))
    lignes = [
        "## GDELT sur BigQuery (GoogleSQL)",
        "",
        f"Fenêtre : {jours} jours depuis le {debut}, pays {', '.join(pays)}. "
        "Volumes estimés en dry run (gratuit, rien n'est exécuté).",
        "",
        "| Requête | Octets scannés (dry run) | Go |",
        "|---|---|---|",
    ]
    try:
        from google.cloud import bigquery

        client = bigdata_gdelt.creer_client()
        lignes.insert(2, f"Volume de la table : {bigdata_gdelt.volume_table(client)}.\n")
    except Exception as exc:
        return lignes + [f"| toutes | non mesuré : {type(exc).__name__}: {str(exc)[:150]} | |"]

    mesures = {}
    for titre, sql in requetes_gdelt(debut).items():
        try:
            if "@pays" in sql:
                config = bigdata_gdelt.config_requete(pays, dry_run=True, use_query_cache=False)
            else:  # SELECT * : pas de paramètre de requête
                config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
            octets = client.query(sql, job_config=config).total_bytes_processed
            mesures[titre[0]] = octets
            lignes.append(f"| {titre} | {octets:,} | {octets / 1e9:,.2f} |")
        except Exception as exc:
            lignes.append(f"| {titre} | non mesuré : {type(exc).__name__}: {str(exc)[:120]} | |")

    if mesures.get("C") and "D" in mesures:  # preuve de l'élagage : D comparé à C
        lignes += ["", f"Élagage des partitions : D lit {mesures['D'] / mesures['C']:.1%} du volume de C."]

    if executer:
        lignes += ["", "### Exécution de la requête optimisée", ""]
        try:
            config = bigdata_gdelt.config_requete(pays, maximum_bytes_billed=int(max_go * 1e9))
            sql = bigdata_gdelt.preparer_sql(lire_sql("gdelt_sentiment_quotidien.sql"), debut)
            depart = time.perf_counter()
            job = client.query(sql, job_config=config)
            df = job.to_dataframe()
            duree = time.perf_counter() - depart
            lignes += [
                f"- Lignes obtenues : {len(df)} (jour x pays)",
                f"- Durée (soumission + résultat) : {duree:.1f} s",
                f"- Octets facturés : {job.total_bytes_billed or 0:,}",
            ]
        except Exception as exc:
            lignes.append(f"- non mesuré : {type(exc).__name__}: {str(exc)[:150]}")
    return lignes


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sans-gdelt", action="store_true")
    p.add_argument("--sans-dolthub", action="store_true")
    p.add_argument("--sans-execution", action="store_true", help="GDELT : dry run seulement")
    p.add_argument("--jours-gdelt", type=int, default=30)
    args = p.parse_args()

    contenu = [
        "# Mesures des requêtes (avant / après)",
        "",
        f"Fichier produit par `python tools/mesurer_requetes.py` le "
        f"{datetime.now():%Y-%m-%d à %H:%M}. Ne pas modifier à la main : relancer le script.",
        "",
    ]
    if not args.sans_dolthub:
        contenu += mesurer_dolthub() + [""]
    if not args.sans_gdelt:
        contenu += mesurer_gdelt(args.jours_gdelt, not args.sans_execution) + [""]

    SORTIE.write_text("\n".join(contenu), encoding="utf-8")
    print("\n".join(contenu))
    print(f"\nÉcrit dans {SORTIE.relative_to(RACINE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
