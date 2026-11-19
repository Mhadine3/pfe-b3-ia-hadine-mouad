-- Objectif : sentiment quotidien de l'actualité par pays (US, France,
--            zone euro), variable explicative du modèle de signaux.
-- Système  : Google BigQuery (GoogleSQL), table publique GDELT 2.0
--            gdelt-bq.gdeltv2.events_partitioned, partitionnée par jour
--            d'ingestion (_PARTITIONTIME).
-- Valeurs remplies par sources/bigdata_gdelt.py (fonction preparer_sql) :
--   {debut}     : premier jour collecté, AAAA-MM-JJ (littéral constant)
--   {debut_int} : le même jour au format de SQLDATE, AAAAMMJJ
--   @pays       : paramètre de requête ARRAY<STRING>, codes pays FIPS
--                 (US, FR, GM = Allemagne...)
-- Pourquoi la date est un littéral et non un paramètre @debut : BigQuery
-- n'élague les partitions que si le filtre sur _PARTITIONTIME est une
-- expression constante. La date est calculée en Python, validée (objet date),
-- puis écrite ici : ce n'est jamais un texte libre, donc pas d'injection.
-- Optimisations :
--   1. filtre constant sur _PARTITIONTIME : seules les partitions de la fenêtre sont lues ;
--   2. 5 colonnes lues au lieu de SELECT * (stockage en colonnes, coût = volume lu) ;
--   3. agrégation côté serveur : une ligne par jour et par pays est rapatriée ;
--   4. pas de LIMIT : il ne réduirait pas le volume scanné.
-- Les colonnes de noms d'acteurs (Actor1Name, Actor2Name) ne sont pas lues.
SELECT
  PARSE_DATE('%Y%m%d', CAST(SQLDATE AS STRING)) AS jour,
  ActionGeo_CountryCode                         AS pays,
  COUNT(*)                                      AS nb_evenements,
  SUM(NumMentions)                              AS nb_mentions,
  ROUND(AVG(AvgTone), 4)                        AS ton_moyen,
  ROUND(AVG(GoldsteinScale), 4)                 AS goldstein_moyen
FROM `gdelt-bq.gdeltv2.events_partitioned`
WHERE _PARTITIONTIME >= TIMESTAMP('{debut}')
  AND SQLDATE >= {debut_int}
  AND ActionGeo_CountryCode IN UNNEST(@pays)
GROUP BY jour, pays
ORDER BY jour, pays
