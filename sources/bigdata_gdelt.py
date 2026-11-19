"""5. SYSTÈME BIG DATA : GDELT 2.0 sur Google BigQuery.

Table : gdelt-bq.gdeltv2.events_partitioned (événements mondiaux tirés de l'actualité).
La requête est dans sql/gdelt_sentiment_quotidien.sql : sentiment agrégé
côté serveur, une ligne par jour et par pays.

Garde-fous sur le coût :
  - dry run (gratuit) : volume scanné estimé AVANT d'exécuter ;
  - refus si l'estimation dépasse GDELT_MAX_GO (fichier .env) ;
  - maximum_bytes_billed : BigQuery refuse lui-même au-delà du seuil.

Fichier brut produit : gdelt/<horodatage>_sentiment.csv
Colonnes : jour, pays, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen
"""
from datetime import date, datetime, timedelta

import pandas as pd

from .common import Lot, SourceError, env, env_liste, lire_sql, log

TABLE = "gdelt-bq.gdeltv2.events_partitioned"
PAYS_DEFAUT = "US,FR,GM,IT,SP,NL,BE"  # codes FIPS (GM = Allemagne, SP = Espagne)
COLONNES = ["jour", "pays", "nb_evenements", "nb_mentions", "ton_moyen", "goldstein_moyen"]
GO = 1e9


def creer_client():
    from google.auth.exceptions import DefaultCredentialsError
    from google.cloud import bigquery

    projet = env("GCP_PROJECT")
    if not projet:
        raise SourceError("BigQuery : GCP_PROJECT absent du fichier .env")
    try:
        return bigquery.Client(project=projet)
    except DefaultCredentialsError:
        raise SourceError(
            "BigQuery : identifiants Google absents, lancer `gcloud auth application-default login`"
        ) from None


def preparer_sql(modele: str, debut: date) -> str:
    """Écrit la date de début dans la requête, en littéral constant.

    BigQuery n'élague les partitions que si le filtre sur _PARTITIONTIME est
    une expression constante ; on ne passe donc pas la date en paramètre @debut.
    Pas de risque d'injection : on n'accepte qu'un objet date (jamais un texte),
    et isoformat() ne produit que des chiffres et des tirets.
    """
    if not isinstance(debut, date) or isinstance(debut, datetime):
        raise SourceError(f"GDELT : date de début invalide {debut!r}")
    sql = modele.format(debut=debut.isoformat(), debut_int=debut.strftime("%Y%m%d"))
    # Les commentaires sont retirés : la requête envoyée ne contient que le SQL.
    return "\n".join(ligne for ligne in sql.splitlines() if not ligne.strip().startswith("--"))


def config_requete(pays: list[str], **options):
    """Les pays restent un paramètre de requête : ils ne servent pas à l'élagage."""
    from google.cloud import bigquery

    return bigquery.QueryJobConfig(
        query_parameters=[bigquery.ArrayQueryParameter("pays", "STRING", pays)],
        **options,
    )


def estimer_go(client, sql: str, job_config) -> float:
    """Dry run : volume scanné en Go, sans rien exécuter ni facturer."""
    job = client.query(sql, job_config=job_config)
    return job.total_bytes_processed / GO


def collecter(jours: int = 30, apercu: bool = False, client=None) -> list[Lot]:
    from google.api_core.exceptions import GoogleAPIError

    max_go = float(env("GDELT_MAX_GO", "10"))
    pays = env_liste("GDELT_PAYS", PAYS_DEFAUT)
    if apercu:
        jours = min(jours, 3)
    debut = date.today() - timedelta(days=jours)
    sql = preparer_sql(lire_sql("gdelt_sentiment_quotidien.sql"), debut)

    try:
        client = client or creer_client()
        log.info("GDELT : volume de la table %s", volume_table(client))

        # 1. Estimation à blanc, refus au-delà du seuil
        go = estimer_go(client, sql, config_requete(pays, dry_run=True, use_query_cache=False))
        log.info("GDELT : %d jours, %.2f Go scannés estimés (seuil %.1f Go)", jours, go, max_go)
        if go > max_go:
            raise SourceError(
                f"GDELT : requête refusée, {go:.2f} Go estimés > seuil GDELT_MAX_GO={max_go} Go"
            )

        # 2. Exécution, avec un plafond de facturation contrôlé par BigQuery
        config = config_requete(pays, maximum_bytes_billed=int(max_go * GO))
        df = client.query(sql, job_config=config).to_dataframe()
    except GoogleAPIError as exc:
        raise SourceError(f"GDELT : erreur BigQuery ({type(exc).__name__}: {str(exc)[:200]})") from None

    if df.empty:
        raise SourceError("GDELT : aucune ligne renvoyée sur la fenêtre")
    return [("gdelt", "sentiment", df[COLONNES])]


def volume_table(client) -> str:
    """Taille de la table (métadonnées, gratuit) : preuve du volume big data."""
    t = client.get_table(TABLE)
    return f"{t.num_rows:,} lignes, {t.num_bytes / GO:,.0f} Go"


if __name__ == "__main__":
    for _, _, df in collecter(apercu=True):
        print(pd.DataFrame(df).head(10).to_string(index=False))
