"""5. SYSTÈME BIG DATA : GDELT 2.0 sur Google BigQuery.

Table : gdelt-bq.gdeltv2.events_partitioned (événements mondiaux tirés de l'actualité).
Optimisations documentées :
  - filtre sur la partition _PARTITIONTIME (on ne lit que quelques jours) ;
  - projection de 8 colonnes au lieu de SELECT * (stockage en colonnes) ;
  - filtre pays : US, France et principaux pays de la zone euro (codes FIPS) ;
  - dry run avant exécution pour afficher les octets scannés.
Les colonnes de noms d'acteurs (Actor1Name, Actor2Name) ne sont pas lues :
elles peuvent désigner des personnes.
"""
import pandas as pd

from .common import N, env

TABLE = "gdelt-bq.gdeltv2.events_partitioned"
PAYS = ("US", "FR", "GM", "IT", "SP", "NL", "BE", "FI")  # codes FIPS (GM = Allemagne)
PLAFOND_OCTETS = 100 * 10**9  # BigQuery refuse la requête au-delà (quota gratuit : 1 To/mois)

SQL = f"""
SELECT
  SQLDATE,
  ActionGeo_CountryCode AS pays,
  EventRootCode         AS type_evenement,
  GoldsteinScale        AS score_goldstein,
  NumMentions           AS nb_mentions,
  NumSources            AS nb_sources,
  AvgTone               AS ton_moyen,
  SOURCEURL             AS url_source
FROM `{TABLE}`
WHERE _PARTITIONTIME >= TIMESTAMP(DATE_SUB(CURRENT_DATE(), INTERVAL 3 DAY))
  AND ActionGeo_CountryCode IN {PAYS}
ORDER BY NumMentions DESC
LIMIT {N}
"""


def fetch_sentiment(depuis: str, jusqua: str) -> pd.DataFrame:
    """Sentiment agrégé par pays et par jour, calculé directement dans BigQuery.

    Mêmes optimisations que SQL ci-dessus. Aucune URL ni nom d'acteur ne sort :
    seuls des agrégats par pays arrivent dans notre base. Les dates viennent de
    date.isoformat() côté appelant, jamais d'une saisie.
    """
    from google.cloud import bigquery

    sql = f"""
    SELECT
      PARSE_DATE('%Y%m%d', CAST(SQLDATE AS STRING)) AS date_sentiment,
      ActionGeo_CountryCode AS code_pays,
      COUNT(*)              AS nb_evenements,
      SUM(NumMentions)      AS nb_mentions,
      SUM(AvgTone * NumMentions) / NULLIF(SUM(NumMentions), 0) AS ton_moyen,
      AVG(GoldsteinScale)   AS goldstein_moyen
    FROM `{TABLE}`
    WHERE _PARTITIONTIME >= TIMESTAMP('{depuis}')
      AND SQLDATE BETWEEN {depuis.replace('-', '')} AND {jusqua.replace('-', '')}
      AND ActionGeo_CountryCode IN {PAYS}
    GROUP BY date_sentiment, code_pays
    """
    client = bigquery.Client(project=env("GCP_PROJECT"))
    dry = client.query(
        sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
    )
    print(f"   octets scannés (dry run) : {dry.total_bytes_processed / 1e9:.2f} Go")
    config = bigquery.QueryJobConfig(maximum_bytes_billed=PLAFOND_OCTETS)
    return client.query(sql, job_config=config).to_dataframe()


def fetch() -> pd.DataFrame:
    from google.cloud import bigquery

    client = bigquery.Client(project=env("GCP_PROJECT"))

    t = client.get_table(TABLE)  # métadonnées : gratuit
    print(f"   volume de la table : {t.num_rows:,} lignes, {t.num_bytes / 1e9:,.0f} Go")

    dry = client.query(
        SQL, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
    )
    print(f"   octets scannés par la requête (dry run) : {dry.total_bytes_processed / 1e9:.2f} Go")

    return client.query(SQL).to_dataframe()


if __name__ == "__main__":
    print(fetch().to_string(index=False))
