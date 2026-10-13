# Fiche de sources

| Nom et prénom | Titre provisoire du projet | Commanditaire |
|---|---|---|
| HADINE Mouad | Système de signaux de trading explicables par IA | Média financier éducatif (fictif) |

## Le besoin, en deux phrases

Le média veut chaque jour un signal d'achat/vente explicable sur des actions, ETF et marchés de l'énergie (US, France, zone euro), calculé à partir des prix, de la macroéconomie et du sentiment de l'actualité. Ce signal et les trades simulés qui en découlent servent de base à son contenu quotidien.

## Sources de données

| Nature | Source exacte | Mode d'accès | Volume | Licence / accord | Données perso |
|---|---|---|---|---|---|
| Service web REST | EODHD API, `/api/eod/{ticker}` : US, Euronext Paris, Xetra, dont valeurs et ETF énergie | HTTPS GET, JSON, clé gratuite | Fin de journée, milliers de tickers US et européens | Conditions EODHD, offre gratuite limitée, usage perso | Aucune |
| Fichier de données | FRED + BCE : CSV VIX, taux Fed/BCE, inflation, pétrole WTI/Brent, gaz US/Europe | Téléchargement HTTPS, CSV | ~9 000 lignes/série quotidienne depuis 1990 | Domaine public ; VIX © CBOE : usage interne | Aucune |
| Scraping | Wikipedia : compositions S&P 500, CAC 40, Euro Stoxx 50 | requests + BeautifulSoup, robots.txt vérifié | ~600 lignes (univers d'actifs) | CC BY-SA 4.0, attribution | Aucune |
| Base de données | DoltHub `post-no-preference/stocks`, table `ohlcv` (SQL, compatible MySQL) | Requêtes SQL (API DoltHub ou `dolt clone`) | ~16 000 symboles US, prix quotidiens | Données publiques, clonables sans compte | Aucune |
| Système big data | GDELT 2.0 sur BigQuery, `gdelt-bq.gdeltv2.events_partitioned` | SQL BigQuery, filtres `_PARTITIONTIME` et pays (US, FR, UE), colonnes projetées | Centaines de millions de lignes, centaines de Go | Libre d'usage, citation de GDELT | Noms d'acteurs : colonnes non lues |

## Big data : les trois conditions

- **Langage de requête propre** : SQL BigQuery (GoogleSQL).
- **Volume** : centaines de millions de lignes, bien au-delà de 10 M lignes / 1 Go (affiché par le script).
- **Optimisation documentée** : filtre de partition, projection de colonnes, filtre pays, dry run.
