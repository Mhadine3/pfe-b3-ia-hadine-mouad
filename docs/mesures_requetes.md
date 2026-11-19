# Mesures des requêtes (avant / après)

Fichier produit par `python tools/mesurer_requetes.py` le 2026-11-19 à 15:27. Ne pas modifier à la main : relancer le script.

## DoltHub (SQL, table `ohlcv`)

Cas mesuré : symbole XOM, semaine du 2024-06-03 au 2024-06-08 (exclu). Durée = médiane de 3 appels pour C, un seul appel pour A et B (arrêt au bout de 75 s), réseau compris.

| Version | Durée médiane (s) | Lignes | Colonnes |
|---|---|---|---|
| A. SELECT *, fonction sur la date | non mesuré : SourceError: DoltHub : requête refusée (query error: context deadline exceeded) | | |
| B. Plage de dates (>= et <) sur la clé | 40.44 | 5 | 7 |
| C. sql/dolthub_ohlcv.sql (dates exactes, IN) | 0.24 | 5 | 7 |

### Requêtes et plans d'exécution

**A. SELECT *, fonction sur la date**

```sql
SELECT * FROM ohlcv WHERE DATE_FORMAT(`date`, '%Y-%m-%d') >= '2024-06-03' AND DATE_FORMAT(`date`, '%Y-%m-%d') < '2024-06-08' AND act_symbol = 'XOM' ORDER BY `date`
```

Plan (EXPLAIN) :

```
1 | SELECT | NULL | NULL | NULL | NULL | NULL | NULL | NULL | NULL | 0 | 
```

**B. Plage de dates (>= et <) sur la clé**

```sql
SELECT `date`, act_symbol, `open`, high, low, `close`, volume FROM ohlcv WHERE `date` >= '2024-06-03' AND `date` < '2024-06-08' AND act_symbol = 'XOM' ORDER BY `date`
```

Plan (EXPLAIN) :

```
1 | SELECT | NULL | NULL | NULL | NULL | NULL | NULL | NULL | NULL | 0 | 
```

**C. sql/dolthub_ohlcv.sql (dates exactes, IN)**

```sql
SELECT `date`, act_symbol, `open`, high, low, `close`, volume FROM ohlcv WHERE `date` IN ('2024-06-03', '2024-06-04', '2024-06-05', '2024-06-06', '2024-06-07') AND act_symbol IN ('XOM') ORDER BY `date`, act_symbol
```

Plan (EXPLAIN) :

```
1 | SELECT | NULL | NULL | NULL | NULL | NULL | NULL | NULL | NULL | 0 | 
```


## GDELT sur BigQuery (GoogleSQL)

Volume de la table : 922,159,913 lignes, 400 Go.

Fenêtre : 30 jours depuis le 2026-10-20, pays US, FR, GM, IT, SP, NL, BE. Volumes estimés en dry run (gratuit, rien n'est exécuté).

| Requête | Octets scannés (dry run) | Go |
|---|---|---|
| A. SELECT * sans filtre | 400,020,165,937 | 400.02 |
| B. SELECT * avec LIMIT 10 | 400,020,165,937 | 400.02 |
| C. Colonnes utiles et agrégation, sans filtre de partition | 33,083,985,492 | 33.08 |
| D. Requête optimisée (sql/gdelt_sentiment_quotidien.sql) | 185,612,992 | 0.19 |

Élagage des partitions : D lit 0.6% du volume de C.

### Exécution de la requête optimisée

- Lignes obtenues : 217 (jour x pays)
- Durée (soumission + résultat) : 2.1 s
- Octets facturés : 0
