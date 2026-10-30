# Système de signaux de trading explicables par IA

PFE Bachelor 3 Développeur Data & IA — ECE Lyon (RNCP 37827, bloc 1)
Auteur : **HADINE Mouad**

## Le projet

**Commanditaire (fictif)** : un média financier éducatif.

**Le besoin** : le média veut chaque jour un signal d'achat/vente explicable sur des actions, ETF et marchés de l'énergie (US, France, zone euro), calculé à partir des prix, de la macroéconomie et du sentiment de l'actualité. Ce signal et les trades simulés qui en découlent servent de base à son contenu quotidien.

**Approche prévue** : un modèle XGBoost par marché (US, France/zone euro, énergie), comparé à un modèle global, validé en walk-forward chronologique. Les trades sont simulés (paper trading), jamais réels.

Ce dépôt couvre l'extraction des 5 sources de données, leur agrégation dans une base PostgreSQL et une API REST de consultation.

## Les 5 sources

| # | Nature | Source | Rôle dans le projet |
|---|--------|--------|---------------------|
| 1 | Service web REST | API EODHD (`/api/eod/{ticker}`) | Cours quotidiens US, Euronext Paris, Xetra, dont valeurs énergie |
| 2 | Fichier de données | CSV FRED + BCE | VIX, pétrole WTI/Brent, gaz, taux Fed, inflation zone euro |
| 3 | Scraping | Wikipedia (S&P 500, CAC 40, Euro Stoxx 50) | Univers d'actifs et secteurs |
| 4 | Base de données | DoltHub `post-no-preference/stocks`, table `ohlcv` (SQL) | Long historique de prix US |
| 5 | Système big data | GDELT 2.0 sur BigQuery | Sentiment de l'actualité (ton, mentions) par pays |

Détail (volume, licence, données personnelles) : [`docs/fiche_sources.md`](docs/fiche_sources.md).

## Structure

```
extract.py                    lance l'extraction : 10 lignes par source
aggregate.py                  réunit les 5 sources dans PostgreSQL
aggregation/
  regles.py                   nettoyage et harmonisation (fonctions pures)
  chargement.py               écriture en base et journal des chargements
api/
  main.py                     API REST en lecture seule (FastAPI)
db/
  schema.sql                  tables, données de référence et vues
  generer_diagrammes.py       MCD et MLD générés depuis la base
tests/                        tests des règles et de l'API
sources/
  rest_eodhd.py               1. appel de l'API REST EODHD
  fichier_fred_bce.py         2. téléchargement et lecture des CSV FRED et BCE
  scraping_wikipedia.py       3. scraping des compositions d'indices
  db_dolthub.py               4. requête SQL sur la base DoltHub
  bigdata_gdelt.py            5. requête BigQuery optimisée sur GDELT
  common.py                   réglages partagés (nombre de lignes, User-Agent)
docs/
  fiche_sources.md            fiche de sources
  modele_donnees.md           modèle Merise (MCD, MLD) et règles d'agrégation
  mcd.png, mld.png            schémas du MCD et du MLD (aussi en SVG et HTML)
  veille.md                   entrées de veille hebdomadaires
```

## Procédure d'exécution

Prérequis : Python 3.10+ et, pour la source big data, un compte Google Cloud (offre gratuite : 1 To de requêtes par mois).

```bash
# 1. Récupérer le projet
git clone https://github.com/<utilisateur>/pfe-b3-ia-hadine-mouad.git
cd pfe-b3-ia-hadine-mouad

# 2. Environnement Python
python -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt

# 3. Configuration
cp .env.example .env               # Windows : copy .env.example .env
#    puis renseigner EODHD_API_KEY (optionnel) et GCP_PROJECT

# 4. Authentification BigQuery (une seule fois)
gcloud auth application-default login

# 5. Extraction
python extract.py                       # les 5 sources
python extract.py rest scraping         # ou seulement certaines
```

Sources disponibles : `rest`, `fichier`, `scraping`, `db`, `bigdata`.
Chaque source est isolée : si l'une échoue (réseau, clé manquante, site modifié), les autres s'affichent quand même et l'erreur est indiquée. Chaque fichier de `sources/` peut aussi se lancer seul : `python -m sources.rest_eodhd`.

Sans clé ni compte, les sources 2, 3 et 4 fonctionnent directement, et la source 1 avec le jeton `demo` (ticker `AAPL.US`).

## Agrégation dans PostgreSQL

```bash
# 1. Créer la base, puis renseigner DATABASE_URL dans .env
createdb -h localhost -U postgres pfe_signaux

# 2. Agréger (le schéma est appliqué automatiquement)
python aggregate.py                          # historique depuis 2021-01-01
python aggregate.py --depuis 2024-01-01      # historique plus court
python aggregate.py univers macro dataset    # seulement certaines étapes
```

Étapes : `univers`, `macro`, `dolthub`, `eodhd`, `gdelt`, `dataset`. Le script est relançable : il reprend où il s'était arrêté et ne crée pas de doublon. Chaque exécution est tracée dans `execution_chargement` (lignes lues, rejetées par motif, écrites). La table finale pour le modèle est `dataset_quotidien`.

## Modèle de données (Merise)

Détail des entités, des cardinalités et des règles d'agrégation : [`docs/modele_donnees.md`](docs/modele_donnees.md). Le modèle physique est [`db/schema.sql`](db/schema.sql).

### Modèle conceptuel (MCD)

15 entités et 16 associations.

![MCD Merise : 15 entités reliées par 16 associations, avec leurs cardinalités](docs/mcd.png)

### Modèle logique (MLD)

16 tables et 17 clés étrangères. L'association n,n APPARTENIR_À devient la table `composition_indice`.

![MLD : 16 tables, chaque flèche va d'une clé étrangère vers la table référencée](docs/mld.png)

## API REST

```bash
uvicorn api.main:app --reload
```

Documentation interactive : http://127.0.0.1:8000/docs

| Route | Contenu |
|---|---|
| `GET /sante` | état de la base et fraîcheur des données |
| `GET /chargements` | journal des chargements |
| `GET /marches` | marchés et nombre d'actifs |
| `GET /actifs`, `GET /actifs/{ticker}` | actifs, filtres `marche`, `secteur`, `indice` |
| `GET /actifs/{ticker}/cours` | cours consolidés, filtres `debut`, `fin` |
| `GET /indicateurs`, `GET /indicateurs/{code}/observations` | macroéconomie et énergie |
| `GET /sentiment` | sentiment GDELT, filtres `pays`, `debut`, `fin` |
| `GET /dataset` | table finale, filtres `jour`, `marche`, `ticker` |
| `GET /signaux` | signaux du modèle (vide tant qu'aucun modèle n'a tourné) |

L'API ne fait que lire : sa connexion est en lecture seule. Elle n'a pas d'authentification, elle est prévue pour un usage local.

## Tests

```bash
python -m pytest
```

Les tests de l'API ont besoin d'une base chargée (`DATABASE_URL`) ; ils sont ignorés sinon.

## Optimisation big data (GDELT)

- **Partition** : filtre sur `_PARTITIONTIME` (3 derniers jours) au lieu de parcourir toute la table.
- **Projection** : 8 colonnes lues au lieu de `SELECT *` ; BigQuery stocke en colonnes et ne facture que celles lues.
- **Filtre pays** : US, France et pays de la zone euro.
- **Dry run** : les octets scannés sont affichés avant l'exécution.

## Données personnelles

Aucune donnée personnelle n'est collectée. Les colonnes GDELT de noms d'acteurs (qui peuvent désigner des personnes) ne sont pas lues. Les clés d'API restent dans `.env`, exclu du dépôt.
