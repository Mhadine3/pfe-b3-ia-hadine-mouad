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
| Filtre de date | `date >= debut AND date < fin` | borne la période collectée (`--depuis`) ; borne de fin exclue pour que deux paquets consécutifs ne se chevauchent pas |
| Filtre de symbole | `act_symbol = '...'` | on ne veut que les actifs de l'univers (`DOLTHUB_SYMBOLES`), pas les ~16 000 symboles de la table |
| Jointure | aucune | une seule table suffit ; l'univers (secteur, indice) vient du scraping et est joint plus tard dans PostgreSQL |
| Tri | `ORDER BY date` | fichier brut lisible dans l'ordre chronologique, comme le walk-forward |

### Optimisation

1. **Filtre sur la clé primaire, avec des dates en littéral.** C'est l'optimisation qui porte vraiment. La clé primaire de `ohlcv` est `(date, act_symbol)`, et la date en est la première colonne. Écrire `YEAR(date) = 2024` oblige le moteur à calculer `YEAR()` sur chaque ligne et l'empêche d'utiliser la clé ; comparer `date` à deux dates écrites en littéral (`'2024-01-01'`, `'2025-01-01'`) lui permet de ne parcourir que la plage voulue de la clé. Le plan `EXPLAIN` des deux versions le montre.
2. **Colonnes nommées au lieu de `SELECT *`** : c'est une bonne pratique plus qu'un gain. Si la table n'a que ces 7 colonnes, les deux versions lisent la même chose ; l'intérêt est que le fichier brut garde le même format si la table gagne des colonnes. L'effet réel est chiffré par la mesure (colonne « Colonnes » de `docs/mesures_requetes.md`).
3. **Découpage en paquets** (un symbole, une année au plus par appel, fonction `paquets`) : une requête trop large dépasse le délai du serveur DoltHub (« context deadline exceeded ») ou la limite de lignes de l'API. Un résultat tronqué (`RowLimit`) est traité comme une erreur, jamais accepté en silence.
4. **Nouvel essai espacé** si le serveur répond « deadline exceeded » (4 essais, attente croissante).

Le plan d'exécution (`EXPLAIN`) des deux versions est relevé par le script de mesure, pour vérifier l'usage de la clé primaire.

### Mesure avant / après

Comparaison sur un cas fixe (XOM, année 2024). La différence attendue vient surtout du filtre sur la date (optimisation 1) :

- **Avant** : `SELECT * FROM ohlcv WHERE YEAR(date) = 2024 AND act_symbol = 'XOM'`
- **Après** : la requête de `sql/dolthub_ohlcv.sql`

Durée médiane de 3 appels, lignes, colonnes et plans : **à mesurer avec `python tools/mesurer_requetes.py`**, résultats dans [`docs/mesures_requetes.md`](mesures_requetes.md).

### Résultat

Nombre de lignes et durée de la collecte complète : bilan du journal `logs/extraction_<horodatage>.log` (ligne `dolthub` du bilan et une ligne par symbole). Pour le cas mesuré : voir `docs/mesures_requetes.md`. **À mesurer avec `python tools/mesurer_requetes.py`.**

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

Chiffres : **à mesurer avec `python tools/mesurer_requetes.py`** (ou `--sans-execution` pour les seuls dry runs, gratuits), résultats dans [`docs/mesures_requetes.md`](mesures_requetes.md). Le volume total de la table (métadonnées, gratuit) y est aussi relevé.

### Résultat

Nombre de lignes (jour × pays), durée d'exécution et octets facturés de la requête optimisée : relevés par le même script, section « Exécution de la requête optimisée » de `docs/mesures_requetes.md`. À chaque collecte, le journal indique aussi le volume estimé et le nombre de lignes sauvegardées. **À mesurer avec `python tools/mesurer_requetes.py`.**
