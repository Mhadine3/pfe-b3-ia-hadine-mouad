# Requêtes SQL d'extraction (C2)

Deux requêtes, chacune dans le langage de son système, versionnées dans `sql/` et lues par le code (aucune requête n'est écrite en dur dans les scripts) :

| Système | Langage | Fichier | Utilisée par |
|---|---|---|---|
| Base de données DoltHub | SQL (dialecte MySQL) | [`sql/dolthub_ohlcv.sql`](../sql/dolthub_ohlcv.sql) | `sources/db_dolthub.py` |
| Big data GDELT sur BigQuery | GoogleSQL | [`sql/gdelt_sentiment_quotidien.sql`](../sql/gdelt_sentiment_quotidien.sql) | `sources/bigdata_gdelt.py` |

Les chiffres des rubriques « Mesure » et « Résultat » ne sont pas écrits à la main : ils sont produits par le script de mesure, dans [`docs/mesures_requetes.md`](mesures_requetes.md).

```bash
python tools/mesurer_requetes.py                  # DoltHub + BigQuery (dry run puis exécution)
python tools/mesurer_requetes.py --sans-execution # BigQuery en dry run seulement (gratuit)
```

---

## 1. DoltHub : cours quotidiens OHLCV

### Objectif

Récupérer le long historique des cours quotidiens (ouverture, plus haut, plus bas, clôture, volume) des actions US suivies, pour entraîner et valider le modèle de signaux en walk-forward sur plusieurs années. Fichier brut produit : `data/raw/dolthub/<horodatage>_ohlcv.csv`.

### Requête

[`sql/dolthub_ohlcv.sql`](../sql/dolthub_ohlcv.sql), paramétrée par `{symbole}`, `{debut}` (inclus) et `{fin}` (exclue).

```sql
SELECT `date`, act_symbol, `open`, high, low, `close`, volume
FROM ohlcv
WHERE `date` >= '{debut}'
  AND `date` < '{fin}'
  AND act_symbol = '{symbole}'
ORDER BY `date`
```

L'API HTTP de DoltHub reçoit une chaîne SQL sans paramètres liés. Les paramètres sont donc validés avant d'être insérés (`preparer_sql`) : symbole limité à `[A-Z0-9.-]`, dates construites par `date.fromisoformat`. Une valeur comme `XOM' OR '1'='1` est refusée (test `test_dolthub_requete_lue_dans_sql_et_parametree`).

### Choix

| Élément | Choix | Pourquoi |
|---|---|---|
| Colonnes | les 7 colonnes utiles, nommées | ce sont exactement les colonnes du format des données brutes (`date, act_symbol, open, high, low, close, volume`, voir `docs/backlog.md`) ; nommer les colonnes rend le fichier stable si la table gagne des colonnes |
| Filtre de date | `date IN ('2024-06-03', '2024-06-04', …)` : la liste des jours ouvrés du mois | borne la période collectée (`--depuis`) ; des valeurs exactes plutôt qu'une plage, voir l'optimisation 1 |
| Filtre de symbole | `act_symbol IN ('XOM', 'CVX', …)` | on ne veut que les actifs de l'univers (`DOLTHUB_SYMBOLES`), pas les ~16 000 symboles de la table |
| Jointure | aucune | une seule table suffit ; l'univers (secteur, indice) vient du scraping et est joint plus tard dans PostgreSQL |
| Tri | `ORDER BY date, act_symbol` | fichier brut lisible dans l'ordre chronologique, comme le walk-forward |

### Optimisation

1. **Des valeurs exactes pour les deux colonnes de la clé primaire.** C'est l'optimisation qui porte. La clé primaire de `ohlcv` est `(date, act_symbol)`. J'ai d'abord écrit un filtre de plage (`date >= '2024-06-01' AND date < '2024-07-01'`), en pensant que le moteur ne lirait que cette plage de la clé. La collecte réelle du 19 novembre 2026 a montré le contraire : DoltHub coupait chaque appel (« context deadline exceeded »). J'ai alors mesuré, depuis mon navigateur, sur l'API DoltHub :

   | Requête (symbole XOM sauf mention) | Durée | Lignes |
   |---|---|---|
   | un jour exact : `date = '2024-06-03' AND act_symbol = 'XOM'` | 0,4 s | 1 |
   | une semaine en plage : `date >= '2024-06-01' AND date < '2024-06-08'` | 40,4 s | 5 |
   | un mois en plage | délai dépassé | – |
   | un mois en valeurs exactes, 7 symboles : `date IN (22 jours) AND act_symbol IN (7)` | 5,3 s | 133 |
   | six mois en valeurs exactes, 7 symboles | 36,4 s | 868 |

   Le moteur Dolt traite une liste de valeurs exactes comme des recherches directes dans la clé primaire, alors qu'une plage de dates le fait parcourir beaucoup plus de lignes. La requête envoie donc la liste des jours ouvrés et la liste des symboles. Les jours fériés, absents de la table, ne renvoient simplement rien.
2. **Pas de fonction sur la colonne de date.** `YEAR(date) = 2024` obligerait le moteur à calculer `YEAR()` sur chaque ligne de la table et l'empêcherait d'utiliser la clé.
3. **Colonnes nommées au lieu de `SELECT *`** : c'est une bonne pratique plus qu'un gain. La table n'a que ces 7 colonnes, donc les deux versions lisent la même chose ; l'intérêt est un fichier brut au format stable si la table évolue.
4. **Découpage en paquets** (un mois et au plus 20 symboles par appel, fonction `paquets`) : la durée croît avec le nombre de clés demandées (six mois approchent déjà le délai du serveur). Un résultat tronqué (`RowLimit`) est traité comme une erreur, jamais accepté en silence.
5. **Nouvel essai espacé** si le serveur répond « deadline exceeded » (4 essais, attente croissante).

### Mesure avant / après

Le tableau ci-dessus vient de mesures faites à la main le 19 novembre 2026. Le script `tools/mesurer_requetes.py` les rejoue sur un cas fixe (XOM, semaine du 3 au 7 juin 2024) et écrit les résultats dans [`docs/mesures_requetes.md`](mesures_requetes.md), avec les plans `EXPLAIN` :

- **A** : `SELECT *` avec `YEAR(date) = 2024 AND MONTH(date) = 6` ;
- **B** : plage de dates `date >= … AND date < …` ;
- **C** : la requête de `sql/dolthub_ohlcv.sql` (valeurs exactes).

Les versions A et B ne sont lancées qu'une fois, sans nouvel essai, avec un arrêt au bout de 75 s : un délai dépassé est en soi le résultat.

Résultat du script, dernier lancement du 19 novembre 2026 (celui de `docs/mesures_requetes.md`) :

| Version | Durée | Lignes |
|---|---|---|
| A. fonction sur la date | délai du serveur dépassé | – |
| B. plage de dates | 40,4 s | 5 |
| C. valeurs exactes (`sql/dolthub_ohlcv.sql`) | 0,24 s (médiane de 3) | 5 |

À résultat identique, la requête retenue est plus de 30 fois plus rapide que la plage de dates. Les durées varient d'un lancement à l'autre (charge du serveur, réseau) : sur trois lancements le même jour, B a pris de 40 à 52 s (ou dépassé le délai) et C de 0,2 à 1,5 s ; l'écart reste toujours du même ordre. Le script relève aussi `EXPLAIN`, mais l'API DoltHub renvoie un plan vide (une ligne de `NULL`) : la preuve de l'optimisation est donc la durée mesurée, pas le plan.

### Résultat

Nombre de lignes et durée de la collecte complète : bilan du journal `logs/extraction_<horodatage>.log` (ligne `db` du bilan). Pour le cas fixe : `docs/mesures_requetes.md`.

---

## 2. GDELT sur BigQuery : sentiment quotidien par pays

### Objectif

Mesurer chaque jour le ton de l'actualité dans les pays des marchés suivis (US, France, zone euro), comme variable explicative du modèle et matière à expliquer les signaux. Fichier brut produit : `data/raw/gdelt/<horodatage>_sentiment.csv`, une ligne par jour et par pays : `jour, pays, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen`.

### Requête

[`sql/gdelt_sentiment_quotidien.sql`](../sql/gdelt_sentiment_quotidien.sql). La date de début est écrite dans la requête en **littéral constant** par `bigdata_gdelt.preparer_sql` ; les pays restent un paramètre de requête BigQuery (`@pays`, ARRAY<STRING>) passé par `bigdata_gdelt.config_requete`.

Pourquoi un littéral pour la date et pas un paramètre `@debut` : BigQuery n'élague les partitions (ne lit que celles de la fenêtre) que si le filtre sur `_PARTITIONTIME` est une **expression constante**. Sa documentation ne garantit pas l'élagage avec un paramètre de requête. La date est donc calculée en Python (`date.today() - timedelta(days=30)`), vérifiée (seul un objet `date` est accepté, test `test_gdelt_filtre_de_partition_en_litteral_constant`), puis écrite au format `AAAA-MM-JJ`. Ce n'est jamais un texte saisi : il n'y a donc pas de risque d'injection SQL.

```sql
SELECT
  PARSE_DATE('%Y%m%d', CAST(SQLDATE AS STRING)) AS jour,
  ActionGeo_CountryCode                         AS pays,
  COUNT(*)                                      AS nb_evenements,
  SUM(NumMentions)                              AS nb_mentions,
  ROUND(AVG(AvgTone), 4)                        AS ton_moyen,
  ROUND(AVG(GoldsteinScale), 4)                 AS goldstein_moyen
FROM `gdelt-bq.gdeltv2.events_partitioned`
WHERE _PARTITIONTIME >= TIMESTAMP('2026-10-18')   -- date de début, en littéral
  AND SQLDATE >= 20261018                          -- même date, format de SQLDATE
  AND ActionGeo_CountryCode IN UNNEST(@pays)
GROUP BY jour, pays
ORDER BY jour, pays
```

### Choix

| Élément | Choix | Pourquoi |
|---|---|---|
| Colonnes lues | `SQLDATE`, `ActionGeo_CountryCode`, `NumMentions`, `AvgTone`, `GoldsteinScale` | le strict nécessaire pour un indicateur de sentiment : date, pays, intensité médiatique (mentions), ton (−100 à +100) et impact sur la stabilité (échelle de Goldstein, −10 à +10) |
| Colonnes écartées | `Actor1Name`, `Actor2Name`, URL, etc. | les noms d'acteurs peuvent désigner des personnes (aucune donnée personnelle collectée) ; les autres ne servent pas le modèle et coûtent du volume |
| Filtre de partition | `_PARTITIONTIME >= TIMESTAMP('AAAA-MM-JJ')`, date en littéral | ne lit que les jours d'ingestion de la fenêtre (30 jours par défaut) ; constante, donc les partitions sont élaguées |
| Filtre de date d'événement | `SQLDATE >= AAAAMMJJ` | une partition récente contient aussi des événements anciens repris par la presse : on ne garde que ceux de la fenêtre |
| Filtre pays | `ActionGeo_CountryCode IN UNNEST(@pays)` | pays où se déroule l'événement, limités aux marchés suivis (`GDELT_PAYS`, codes FIPS : GM = Allemagne, SP = Espagne) |
| Agrégats | `COUNT(*)`, `SUM(NumMentions)`, `AVG(AvgTone)`, `AVG(GoldsteinScale)` | une ligne par jour et par pays, directement joignable aux cours par date et marché |
| Jointure | aucune | une seule table ; la jointure avec les cours se fait dans PostgreSQL |

### Optimisation

Sur BigQuery, le coût et la durée suivent le **volume lu**, pas le nombre de lignes rendues.

1. **Filtre constant sur la colonne de partition** `_PARTITIONTIME` : seules les partitions de la fenêtre sont lues, au lieu de toute la table. La comparaison C/D ci-dessous en est la preuve.
2. **Projection** : 5 colonnes lues au lieu de `SELECT *` ; le stockage en colonnes ne facture que les colonnes lues.
3. **Agrégation côté serveur** : quelques centaines de lignes rapatriées (jours × pays) au lieu de millions d'événements.
4. **Pas de `LIMIT`** : sur BigQuery, `LIMIT` ne réduit pas le volume scanné (mesure B ci-dessous).
5. **Garde-fous de coût** dans `sources/bigdata_gdelt.py` : dry run gratuit avant chaque exécution, refus si l'estimation dépasse `GDELT_MAX_GO` (`.env`), et `maximum_bytes_billed` pour que BigQuery refuse lui-même au-delà du seuil.

### Mesure avant / après

Octets scannés estimés en dry run (gratuit), pour la même fenêtre et les mêmes pays :

| Version | Ce qu'elle montre |
|---|---|
| A. `SELECT *` sans filtre | point de départ : toute la table |
| B. `SELECT * ... LIMIT 10` | le piège : même volume que A |
| C. colonnes utiles et agrégation, sans filtre de partition | gain de la projection seule |
| D. requête optimisée | gain de la projection et du filtre de partition |

C et D sont la même requête, au filtre `_PARTITIONTIME` près : si D lit nettement moins que C, l'élagage des partitions est prouvé. Le script écrit le rapport D/C sous le tableau.

Résultats du 19 novembre 2026 (`python tools/mesurer_requetes.py`, détail dans [`docs/mesures_requetes.md`](mesures_requetes.md)). Volume de la table : 922 millions de lignes, 400 Go.

| Version | Octets scannés (dry run) |
|---|---|
| A. `SELECT *` sans filtre | 400,0 Go |
| B. `SELECT * ... LIMIT 10` | 400,0 Go : `LIMIT` ne réduit pas le volume lu |
| C. colonnes utiles, sans filtre de partition | 33,1 Go |
| D. requête optimisée | 0,19 Go |

La projection seule divise le volume par 12 (A → C). Le filtre de partition le divise encore par environ 180 (C → D : D lit 0,6 % de C) : BigQuery élague bien les partitions avec la date écrite en littéral.

### Résultat

Exécution de la requête optimisée (19 novembre 2026) : 217 lignes (jour × pays) en 2 à 3 s, environ 0,19 Go facturés au premier lancement (0 octet ensuite : BigQuery sert le résultat depuis son cache), dans l'offre gratuite de 1 To par mois. La collecte du même jour donne le même résultat (217 lignes, 0,19 Go estimés, seuil de sécurité de 10 Go).
