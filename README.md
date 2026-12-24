# Système de signaux de trading explicables par IA

PFE Bachelor 3 Développeur Data & IA, ECE Lyon. Titre RNCP 37827, bloc 1 (épreuve E1 : collecte, stockage et mise à disposition des données).
Auteur : **HADINE Mouad**.

Ce README suffit pour installer et faire tourner le projet sur une machine vierge, sous Windows, Linux ou macOS. Les commandes sont données pour les deux familles de systèmes quand elles diffèrent.

## En bref

- **Problème** : produire chaque jour un signal d'achat ou de vente explicable, à partir des prix, de la macroéconomie et de l'actualité.
- **Solution** : une chaîne de données complète, de la collecte à l'API. 5 sources (API REST, fichiers CSV, scraping, SQL, BigQuery) alimentent une base PostgreSQL de 18 tables.
- **Résultat** : 11 346 lignes servies par une API REST en lecture seule, protégée par clé. La requête BigQuery est passée de 400 Go à 0,19 Go lus.
- **Stack** : Python, PostgreSQL, FastAPI, BigQuery, pytest, GitHub Actions.
- **État** : bloc 1 (données) terminé. Le modèle de prédiction XGBoost (bloc 2) n'est pas encore développé.

## Sommaire

1. [Le projet](#1-le-projet)
2. [Les 5 sources](#2-les-5-sources)
3. [La chaîne de données](#3-la-chaîne-de-données)
4. [Structure du dépôt](#4-structure-du-dépôt)
5. [Prérequis](#5-prérequis)
6. [Installation pas à pas](#6-installation-pas-à-pas)
7. [Exécution, dans l'ordre](#7-exécution-dans-lordre)
8. [Sans clés : rejouer sur les données de test](#8-sans-clés--rejouer-sur-les-données-de-test)
9. [Tests](#9-tests)
10. [Purge RGPD et planification](#10-purge-rgpd-et-planification)
11. [Mesure des requêtes](#11-mesure-des-requêtes)
12. [Documentation du projet](#12-documentation-du-projet)
13. [Sécurité, données personnelles, versionnement](#13-sécurité-données-personnelles-versionnement)
14. [GitHub Actions : tests et collecte](#14-github-actions--tests-et-collecte)

## 1. Le projet

**Commanditaire (fictif)** : un média financier éducatif.

**Le besoin** : le média veut chaque jour un signal d'achat ou de vente **explicable** sur des actions, des ETF et des valeurs de l'énergie (États-Unis, France, zone euro). Le signal est calculé à partir des prix, de la macroéconomie et du ton de l'actualité. Ce signal et les trades simulés qui en découlent servent de base à son contenu quotidien.

**Approche prévue (bloc 2)** : un modèle XGBoost par marché (US, EU, ENERGIE), comparé à un modèle global, validé en walk-forward chronologique. Les trades sont simulés (paper trading), jamais réels.

**Ce que couvre ce dépôt (bloc 1)** : l'extraction des 5 sources, leur nettoyage et leur agrégation dans une base PostgreSQL modélisée en Merise, et une API REST protégée qui met le jeu de données à disposition.

## 2. Les 5 sources

| # | Nature | Source | Rôle dans le projet |
|---|---|---|---|
| 1 | Service web REST | API EODHD (`/api/eod/{ticker}`) | cours quotidiens US, Euronext Paris, Xetra, dont valeurs et ETF énergie |
| 2 | Fichier de données | CSV FRED et BCE | VIX, pétrole WTI et Brent, gaz Henry Hub, taux de la Fed, inflation zone euro |
| 3 | Scraping | Wikipedia (S&P 500, CAC 40, Euro Stoxx 50) | univers d'actifs, secteurs, appartenance aux indices |
| 4 | Base de données | DoltHub `post-no-preference/stocks`, table `ohlcv` (SQL) | long historique de prix US |
| 5 | Système big data | GDELT 2.0 sur BigQuery (`gdelt-bq.gdeltv2.events_partitioned`) | ton de l'actualité par pays et par jour |

Accès, volume, licence et données personnelles de chaque source : [`docs/fiche_sources.md`](docs/fiche_sources.md).

## 3. La chaîne de données

```
extract.py ──► data/raw/ ──► aggregate.py ──► PostgreSQL ──► API REST (uvicorn)
 5 sources     fichiers       nettoyage,        18 tables,      lecture seule,
               horodatés      homogénéisation,  18 clés étr.,   clé d'API,
               jamais         import sans       vue dataset_    OpenAPI
               écrasés        doublon           quotidien
```

Trois commandes, à lancer **dans cet ordre** : `python extract.py`, puis `python aggregate.py`, puis `python -m uvicorn api.main:app`. Chacune est détaillée en section 7.

## 4. Structure du dépôt

```
extract.py                  1. collecte des 5 sources -> data/raw/
aggregate.py                2. agrégation et import dans PostgreSQL
sources/                    une fonction de collecte par source
  rest_eodhd.py               1. API REST EODHD
  fichier_fred_bce.py         2. fichiers CSV FRED et BCE
  scraping_wikipedia.py       3. scraping des compositions d'indices
  db_dolthub.py               4. requête SQL sur DoltHub
  bigdata_gdelt.py            5. requête BigQuery sur GDELT
  common.py                   réglages partagés (journal, User-Agent, erreurs)
sql/                        requêtes d'extraction versionnées (DoltHub, GDELT)
aggregation/                chaîne brut -> nettoyé -> homogène -> agrégé -> final
  etapes.py                   les 5 étapes, un fichier intermédiaire par étape
  regles.py                   règles de nettoyage (fonctions pures, testées)
  referentiels.py             valeurs de référence (places, secteurs, pays, séries)
  chargement.py               import idempotent et journal des chargements
db/
  schema.sql                  modèle physique (MPD) : tables, contraintes, vues, rôle api_lecture
  generer_diagrammes.py       MCD et MLD générés, MLD comparé au MPD
  purge_rgpd.py               procédures de tri RGPD (durées de conservation)
api/                        3. API REST FastAPI, en lecture seule
  main.py                     point d'entrée, en-têtes de sécurité, journal d'accès
  securite.py                 authentification par clé, profils, limitation de débit
  cles.py                     création des clés d'API
  routes/                     routes publiques, lecteur et admin
  exporter_openapi.py         export de docs/openapi.json
tools/mesurer_requetes.py   mesures avant/après des requêtes SQL (C2)
tests/                      tests automatiques ; fixtures/raw = données de test
docs/                       documentation (liste en section 12)
IMPORT.md                   création de la base et import (C4)
AVANCEMENT.md               jalon du 27 novembre : fait, bloque, changé, prévu
.env.example                modèle du fichier de configuration
.github/workflows/pfe.yml   GitHub Actions : tests à chaque push, collecte à la demande
```

Dossiers créés à l'exécution, **jamais versionnés** (`.gitignore`) : `.env`, `data/raw/`, `data/etapes/`, `data/archive/`, `logs/`, `.venv/`.

## 5. Prérequis

| Outil | Version | Obligatoire | Usage |
|---|---|---|---|
| Git | toute version récente | oui | récupérer le dépôt |
| Python | 3.10 ou plus (testé en 3.13) | oui | tous les scripts |
| PostgreSQL | 15 ou plus (testé en 16 et 18 ; la 14 n'a plus de correctifs depuis le 12 nov. 2026) | oui | la base ; fournit `createdb` et `psql` |
| Compte Google Cloud | offre gratuite (1 To de requêtes BigQuery par mois, sans carte bancaire avec le bac à sable BigQuery) | pour la source 5 seulement | GDELT |
| Google Cloud CLI (`gcloud`) | toute version récente | pour la source 5 seulement | authentification BigQuery |
| Clé EODHD | offre gratuite | non : sans clé, le jeton `demo` donne `AAPL.US` | source 1 |
| Graphviz (`dot`) | toute version | non | régénérer les schémas MCD et MLD |

Installation des outils :

- **Windows** : Python depuis python.org (cocher « Add python.exe to PATH ») ; PostgreSQL avec l'installeur officiel (EDB), qui demande le mot de passe de l'utilisateur `postgres` ; ajouter `C:\Program Files\PostgreSQL\16\bin` au `PATH` pour avoir `createdb` et `psql` ; Google Cloud CLI avec son installeur.
- **Linux (Debian, Ubuntu)** : `sudo apt install git python3 python3-venv postgresql`, puis Google Cloud CLI selon la documentation de Google.
- **macOS** : `brew install python postgresql@16 google-cloud-sdk`, puis `brew services start postgresql@16`.

## 6. Installation pas à pas

Toutes les commandes se lancent depuis la racine du dépôt.

### 6.1 Récupérer le projet

```bash
git clone https://github.com/Mhadine3/pfe-b3-ia-hadine-mouad.git
cd pfe-b3-ia-hadine-mouad
```

### 6.2 Environnement Python

Linux, macOS :

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell) :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # si refusé : Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
```

Une fois l'environnement activé, la commande est `python` sur tous les systèmes. Toutes les commandes suivantes supposent l'environnement activé.

### 6.3 Fichier de configuration `.env`

```bash
cp .env.example .env                # Windows (PowerShell) : Copy-Item .env.example .env
```

Puis ouvrir `.env` dans un éditeur. Chaque variable y est commentée. Résumé :

| Variable | Obligatoire | Rôle |
|---|---|---|
| `DATABASE_URL` | oui | connexion de l'import : `postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux` |
| `DATABASE_URL_API` | oui pour l'API | connexion de l'API avec le rôle lecture seule `api_lecture` (section 7.3) |
| `API_CLES_LECTEUR`, `API_CLES_ADMIN` | oui pour l'API | **empreintes** des clés d'API, `nom:empreinte` (section 7.4) |
| `EODHD_API_KEY` | non (défaut `demo`) | clé de l'API EODHD (section 6.5) |
| `EODHD_TICKERS` | non | tickers collectés sur EODHD |
| `FICHIERS_DIR` | non | dossier local de CSV FRED et BCE, lus au lieu d'être téléchargés |
| `DOLTHUB_SYMBOLES` | non | symboles US interrogés sur DoltHub |
| `DOLTHUB_TOKEN` | non | jeton DoltHub (base publique : inutile) |
| `GCP_PROJECT` | pour la source 5 | identifiant du projet Google Cloud qui exécute les requêtes |
| `GDELT_MAX_GO` | non (défaut 10) | une requête BigQuery estimée au-delà de ce volume est refusée |
| `GDELT_PAYS` | non | pays de l'actualité, codes FIPS |
| `RAW_DIR` | non (défaut `data/raw`) | fichiers bruts lus par `aggregate.py` ; `tests/fixtures/raw` pour les données de test |
| `ETAPES_DIR` | non (défaut `data/etapes`) | fichiers intermédiaires de l'agrégation |
| `TEST_DATABASE_URL`, `TEST_DATABASE_URL_API` | tests seulement | section 9 |
| `API_LIMITE_PAR_MINUTE` | non (défaut 120) | requêtes par minute et par clé |
| `API_CORS_ORIGINES` | non (défaut : aucune) | sites autorisés à appeler l'API depuis un navigateur |
| `API_DOSSIER_LOGS` | non (défaut `logs/`) | dossier du journal d'accès de l'API |

Le `.env` contient des secrets : il n'est **jamais** versionné.

### 6.4 Créer la base PostgreSQL

```bash
createdb -h localhost -U postgres pfe_signaux
```

Le mot de passe de `postgres` est demandé. Selon le système :

- **Windows** : c'est celui choisi pendant l'installation. Sans `PATH`, la commande complète est `& "C:\Program Files\PostgreSQL\16\bin\createdb.exe" -h localhost -U postgres pfe_signaux`.
- **Linux** : l'utilisateur `postgres` n'a pas de mot de passe après installation. En définir un une fois : `sudo -u postgres psql -c "\password postgres"`.
- **macOS (Homebrew)** : le super-utilisateur porte votre nom de session, pas `postgres`. Créer le rôle une fois : `createuser -s postgres`, puis `psql -d postgres -c "\password postgres"`.

Reporter ce mot de passe dans `DATABASE_URL` du `.env`. Le schéma n'est **pas** à appliquer à la main : `aggregate.py` exécute `db/schema.sql` à chaque lancement (il est rejouable). Détail : [`IMPORT.md`](IMPORT.md).

### 6.5 Clé de l'API EODHD (source 1, facultatif)

1. Créer un compte gratuit sur eodhd.com.
2. Copier le jeton d'API affiché dans le tableau de bord du compte.
3. Le coller dans `.env` : `EODHD_API_KEY=<jeton>`.

Sans clé, le jeton public `demo` ne fonctionne que pour quelques tickers (`AAPL.US`) : les autres sont signalés en erreur dans le journal, sans bloquer la collecte.

### 6.6 Google Cloud et BigQuery (source 5)

1. Sur console.cloud.google.com, créer un projet (gratuit) et noter son **identifiant** (ex. `pfe-signaux-123456`).
2. Ouvrir BigQuery dans ce projet une fois : l'API BigQuery est activée, le bac à sable gratuit suffit.
3. Dans `.env` : `GCP_PROJECT=<identifiant du projet>`.
4. Authentifier la machine, une seule fois (ouvre le navigateur) :

```bash
gcloud auth application-default login
```

Sans compte Google, lancer les autres sources seulement : `python extract.py rest fichier scraping db`.

## 7. Exécution, dans l'ordre

```
1. python extract.py   ──►   2. python aggregate.py   ──►   3. mot de passe api_lecture et clés (une fois)   ──►   4. python -m uvicorn api.main:app
```

### 7.1 Collecter : `extract.py`

```bash
python extract.py                          # les 5 sources
python extract.py rest scraping            # seulement certaines : rest, fichier, scraping, db, bigdata
python extract.py --depuis 2024-01-01      # historique de prix plus court (défaut : 2021-01-01)
python extract.py --jours-gdelt 7          # fenêtre GDELT en jours (défaut : 30)
python extract.py --apercu                 # 10 lignes par source à l'écran, rien n'est sauvegardé
```

- Sortie : `data/raw/<source>/<AAAAMMJJTHHMMSS>_<nom>.csv`, un nouveau fichier par exécution, jamais écrasé.
- Journal : console et `logs/extraction_<horodatage>.log`, avec un bilan par source.
- Une source en échec (réseau, clé, page modifiée) est journalisée ; les autres continuent.
- Code de sortie : `0` si tout a réussi, `1` si au moins une source a échoué.
- Chaque source peut aussi se lancer seule : `python -m sources.rest_eodhd` (de même pour les autres fichiers de `sources/`).

### 7.2 Agréger et importer : `aggregate.py`

```bash
python aggregate.py                          # toutes les étapes, historique depuis 2021-01-01
python aggregate.py --depuis 2024-01-01      # historique plus court
python aggregate.py univers macro dataset    # seulement certaines étapes
python aggregate.py --sans-base              # la chaîne et ses fichiers, sans importer
```

- Étapes, toujours exécutées dans cet ordre : `univers`, `macro`, `dolthub`, `eodhd`, `gdelt`, `dataset`.
- Le script lit le dernier fichier brut de chaque source, applique les règles de nettoyage, puis importe sans doublon : relancé, il n'écrit rien de plus.
- Sorties : fichiers de chaque étape dans `data/etapes/<run_id>/` (dont `impacts.md`, l'impact de chaque règle), journal `logs/agregation_<run_id>.log`, tables `execution_chargement` et `rejet_chargement`.
- La table finale pour le modèle est la vue matérialisée `dataset_quotidien`.
- Code de sortie : `0` tout a réussi ; `1` au moins une étape a échoué ; `2` arrêt avant de commencer (`DATABASE_URL` absente, base injoignable).

Détail, vérifications SQL et relance après échec : [`IMPORT.md`](IMPORT.md).

### 7.3 Mot de passe du rôle `api_lecture` (une seule fois)

Le premier `aggregate.py` crée le rôle `api_lecture`, en lecture seule et sans mot de passe. Lui en donner un (saisie masquée) :

```bash
psql -h localhost -U postgres -d pfe_signaux -c "\password api_lecture"
```

Puis dans `.env` :

```
DATABASE_URL_API=postgresql://api_lecture:<mot_de_passe>@localhost:5432/pfe_signaux
```

### 7.4 Créer les clés de l'API (une fois par client)

L'API est **protégée par une clé d'API** envoyée dans l'en-tête `X-API-Key`. Deux profils : `lecteur` (données) et `admin` (en plus : journal des chargements, contrôle des sources).

```bash
python -m api.cles nouvelle --role lecteur --nom media-redaction
python -m api.cles nouvelle --role admin --nom developpeur
python -m api.cles liste                   # vérifier les clés configurées
```

Chaque commande affiche :

1. la clé, **une seule fois** : à transmettre au client, à ne jamais écrire dans le dépôt ;
2. la ligne à copier dans `.env` (`API_CLES_LECTEUR=media-redaction:<empreinte>`), qui ne contient que l'empreinte SHA-256 de la clé. Plusieurs entrées se séparent par des virgules.

Révoquer une clé : retirer son entrée du `.env`, puis redémarrer l'API.

### 7.5 Lancer l'API

```bash
python -m uvicorn api.main:app             # ajouter --reload en développement
```

- Documentation interactive (OpenAPI, Swagger UI) : http://127.0.0.1:8000/docs ; variante : http://127.0.0.1:8000/redoc. Ces pages et `/openapi.json` sont publiques : elles décrivent l'API sans exposer de donnée.
- Le bouton **Authorize** de `/docs` permet de saisir la clé pour essayer les routes.
- Fichier OpenAPI versionné : [`docs/openapi.json`](docs/openapi.json), régénéré par `python -m api.exporter_openapi`.

Vérifier que tout répond (dans un second terminal) :

```bash
curl http://127.0.0.1:8000/sante                                   # 200, route publique
curl -i http://127.0.0.1:8000/actifs                               # 401 : clé absente
curl -H "X-API-Key: <clé lecteur>" "http://127.0.0.1:8000/dataset?marche=ENERGIE&limit=5"
```

Sous Windows PowerShell, écrire `curl.exe` au lieu de `curl`.

Routes (toutes en `GET`, listes paginées par `limit` de 1 à 1000 et `offset`) :

| Route | Contenu | Profil requis |
|---|---|---|
| `/sante` | état de la base, fraîcheur des données | public |
| `/moi` | profil et nom de la clé envoyée | lecteur |
| `/marches`, `/places`, `/secteurs`, `/indices`, `/pays` | référentiels | lecteur |
| `/actifs`, `/actifs/{ticker}` | univers d'actifs ; filtres `marche`, `secteur`, `indice`, `place`, `type_actif` | lecteur |
| `/actifs/{ticker}/cours` | cours consolidés ; filtres `debut`, `fin` | lecteur |
| `/indicateurs`, `/indicateurs/{code}/observations` | macroéconomie et énergie ; filtres `perimetre`, `frequence`, `debut`, `fin` | lecteur |
| `/sentiment` | sentiment GDELT ; filtres `pays`, `debut`, `fin` | lecteur |
| `/dataset` | table finale du modèle ; filtres `jour`, `debut`, `fin`, `marche`, `ticker`, `pays` | lecteur |
| `/signaux` | signaux explicables (vide tant qu'aucun modèle n'a tourné) | lecteur |
| `/trades` | trades simulés (vide tant qu'aucun modèle n'a tourné) | lecteur |
| `/chargements` | journal des chargements et rejets par motif | admin |
| `/controles/ecarts-sources` | écarts de clôture entre EODHD et DoltHub | admin |

Codes d'erreur : 401 sans clé ou clé inconnue, 403 profil insuffisant, 429 trop de requêtes, 422 paramètre mal formé, 400 filtre incohérent, 404 élément inexistant, 503 base injoignable. Détail, exemples et mesures de sécurité : [`docs/api.md`](docs/api.md).

## 8. Sans clés : rejouer sur les données de test

`tests/fixtures/raw/` contient de petits fichiers bruts au format exact de `data/raw`, avec des défauts volontaires (doublons, lignes tronquées, dates mixtes, prix négatif…). Ils permettent de faire tourner toute la chaîne, base et API comprises, **sans réseau ni clé**. Ce ne sont pas des données réelles.

Le plus simple, sur tous les systèmes : dans `.env`, écrire `RAW_DIR=tests/fixtures/raw`, puis :

```bash
python aggregate.py
```

Ensuite, reprendre aux sections 7.3 à 7.5. Résultat attendu : 7 traitements en `SUCCES`, 31 lignes dans `dataset_quotidien`. Relancé, le bilan affiche 0 ligne écrite et tout en « déjà là » pour les 6 sources : les tables ne reçoivent aucune nouvelle ligne (import sans doublon). Seule l'étape `dataset` affiche encore 31 lignes écrites : elle recalcule la vue `dataset_quotidien` à chaque lancement, sans rien ajouter aux tables. **Vider `RAW_DIR`** avant de travailler sur les vraies données.

Variante sans modifier `.env` :

```bash
RAW_DIR=tests/fixtures/raw python aggregate.py                                  # Linux, macOS
```

```powershell
$env:RAW_DIR="tests/fixtures/raw"; python aggregate.py; Remove-Item Env:RAW_DIR   # Windows
```

## 9. Tests

```bash
python -m pytest
```

Sans base de test, seuls les tests sans base tournent (règles de nettoyage, extraction, documentation OpenAPI, clés) ; les autres sont ignorés (`skipped`). Pour tout lancer, créer une base **dédiée** dont le nom contient `test` (la fixture de l'API la vide) :

```bash
createdb -h localhost -U postgres pfe_signaux_test
```

Puis renseigner dans `.env` (ou dans l'environnement) :

```
TEST_DATABASE_URL=postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux_test
TEST_DATABASE_URL_API=postgresql://api_lecture:<mot_de_passe>@localhost:5432/pfe_signaux_test
```

`TEST_DATABASE_URL_API` est nécessaire dès que le serveur demande un mot de passe (cas par défaut). Le rôle `api_lecture` est commun à tout le serveur : c'est le mot de passe défini en section 7.3.

- `tests/test_regles.py` : chaque règle de nettoyage, sans base.
- `tests/test_extraction.py` : les 5 sources simulées (erreurs, secrets masqués, fichiers jamais écrasés), sans réseau.
- `tests/test_chargement.py` : crée une base temporaire `pfe_test_<aléatoire>`, y charge les fixtures **deux fois**, vérifie l'absence de doublon et le journal, puis la supprime.
- `tests/test_api.py` : 401, 403, 429, 404, 422, 400, pagination, lecture seule, en-têtes de sécurité, journal d'accès.

## 10. Purge RGPD et planification

`db/purge_rgpd.py` applique les durées de conservation du registre ([`docs/rgpd.md`](docs/rgpd.md)) :

| Traitement | Données | Durée |
|---|---|---|
| T1 | `data/raw/` (fichiers bruts) et `data/etapes/` (fichiers intermédiaires, qui en contiennent des copies) | 90 jours |
| T2 | journaux de l'API `logs/api*.log` (IP tronquée) | 180 jours |
| T3 | autres journaux `logs/*.log` | 365 jours |
| T4 | table `execution_chargement` (et `rejet_chargement`) | 12 mois |
| T5 | contrôle des colonnes des fichiers bruts (aucune colonne personnelle) | à chaque passage |

```bash
python db/purge_rgpd.py --dry-run          # affiche ce qui serait supprimé, ne touche à rien
python db/purge_rgpd.py                    # applique
python db/purge_rgpd.py --archiver         # data/raw : archive en zip au lieu de supprimer
```

Planification chaque nuit à 3 h 30.

Linux, macOS (`crontab -e`, puis ajouter la ligne) :

```cron
30 3 * * * cd /chemin/du/projet && .venv/bin/python db/purge_rgpd.py
```

Windows (invite de commandes, une fois) :

```bat
schtasks /Create /SC DAILY /ST 03:30 /TN "PFE purge RGPD" /TR "cmd /c cd /d C:\chemin\du\projet && .venv\Scripts\python.exe db\purge_rgpd.py"
```

Vérifier : `crontab -l`, ou `schtasks /Query /TN "PFE purge RGPD"`. Le script écrit sa sortie dans `logs/purge_rgpd_AAAA-MM.log` : un fichier par mois, supprimé par T3 après 365 jours.

## 11. Mesure des requêtes

Les deux requêtes d'extraction (DoltHub en SQL, GDELT en GoogleSQL) sont documentées dans [`docs/requetes_sql.md`](docs/requetes_sql.md). Leurs mesures avant/après sont produites par un script, jamais écrites à la main :

```bash
python tools/mesurer_requetes.py                   # DoltHub et BigQuery
python tools/mesurer_requetes.py --sans-execution  # BigQuery en estimation seule (gratuit)
python tools/mesurer_requetes.py --sans-gdelt      # DoltHub seulement
```

Résultat écrit dans [`docs/mesures_requetes.md`](docs/mesures_requetes.md). Il faut un accès réseau à DoltHub et, pour GDELT, la configuration de la section 6.6. Pour GDELT, la même requête est estimée avec (D) et sans (C) le filtre de partition : l'écart prouve que BigQuery ne lit que les partitions de la fenêtre.

## 12. Documentation du projet

| Document | Contenu | Compétence |
|---|---|---|
| [`docs/fiche_sources.md`](docs/fiche_sources.md) | les 5 sources : accès, volume, licence, données personnelles | C1 |
| [`docs/requetes_sql.md`](docs/requetes_sql.md) | requêtes SQL : objectif, choix, optimisations | C2 |
| [`docs/mesures_requetes.md`](docs/mesures_requetes.md) | mesures avant/après des requêtes (généré) | C2 |
| [`docs/regles_nettoyage.md`](docs/regles_nettoyage.md) | journal des règles de nettoyage et d'homogénéisation, impacts | C3 |
| [`docs/modele_donnees.md`](docs/modele_donnees.md) | règles de gestion, MCD, MLD, MPD, choix de PostgreSQL | C4 |
| [`docs/mcd.png`](docs/mcd.png), [`docs/mcd.svg`](docs/mcd.svg) | schéma du MCD Merise (décrit en texte dans `modele_donnees.md`) | C4 |
| [`docs/mld.png`](docs/mld.png), [`docs/mld.svg`](docs/mld.svg) | schéma du MLD : 18 tables, 18 clés étrangères (liste textuelle dans `modele_donnees.md`) | C4 |
| [`db/schema.sql`](db/schema.sql) | modèle physique (MPD) | C4 |
| [`IMPORT.md`](IMPORT.md) | création de la base et import : dépendances, commandes, ordre | C4 |
| [`docs/rgpd.md`](docs/rgpd.md) | registre des traitements, procédures de tri, fréquences | C4 |
| [`docs/api.md`](docs/api.md) | API : routes, authentification, autorisation, sécurité OWASP | C5 |
| [`docs/openapi.json`](docs/openapi.json) | documentation de l'API au standard OpenAPI 3.1 | C5 |
| [`docs/rapport_E1.md`](docs/rapport_E1.md) | rapport de l'épreuve E1 | C1 à C5 |
| [`docs/backlog.md`](docs/backlog.md) | backlog, sprints, critères d'acceptation | organisation |
| [`AVANCEMENT.md`](AVANCEMENT.md) | jalon : fait, bloque, changé, prévu | organisation |
| [`docs/veille.md`](docs/veille.md) | entrées de veille hebdomadaires | C6 (bloc 2) |

Régénérer les schémas MCD et MLD (Graphviz requis) : `python db/generer_diagrammes.py`. Le script compare aussi le MLD au MPD et signale tout écart.

## 13. Sécurité, données personnelles, versionnement

- **Secrets** : clés et mots de passe uniquement dans `.env`, exclu de Git. Les journaux masquent les secrets. Le `.env` ne contient que l'empreinte des clés de l'API, pas les clés.
- **API (OWASP API Security Top 10)** : clé d'API obligatoire sauf sur `/sante` et sur les pages de documentation (`/docs`, `/redoc`, `/openapi.json`), publiques par choix car elles ne contiennent aucune donnée, profils lecteur et admin, pagination bornée, limitation de débit, réponses limitées aux champs déclarés, requêtes SQL paramétrées, connexion en lecture seule, erreurs sans détail technique, en-têtes de sécurité. Prévue pour un usage local ; derrière un proxy HTTPS en production. Détail : [`docs/api.md`](docs/api.md), section 6.
- **Données personnelles** : aucune dans les données métier. Les colonnes GDELT de noms d'acteurs et d'URL ne sont pas lues. Le journal de l'API n'écrit qu'une adresse IP tronquée (réseau /24), purgée après 180 jours. Détail : [`docs/rgpd.md`](docs/rgpd.md).
- **Sobriété des requêtes big data** : filtre constant sur la partition (date en littéral validé), 5 colonnes lues au lieu de `SELECT *`, agrégation côté serveur, estimation du volume avant chaque exécution et refus au-delà d'un seuil.
- **Versionnement** : scripts, requêtes SQL, configuration modèle (`.env.example`) et documentation sont versionnés dans ce dépôt Git. Les données (`data/`) et les journaux (`logs/`) ne le sont pas.

## 14. GitHub Actions : tests et collecte

Fichier : [`.github/workflows/pfe.yml`](.github/workflows/pfe.yml). Deux jobs :

| Job | Déclenchement | Ce qu'il fait |
|---|---|---|
| `tests` | chaque push sur `main` ou `bloc1`, et à la demande | machine vierge : installation de `requirements.txt`, service PostgreSQL 16, `db/schema.sql` appliqué deux fois, `aggregate.py` rejoué deux fois sur les données de test (31 lignes, 0 doublon), puis `python -m pytest` avec la base de test |
| `collecte` | à la demande seulement (onglet **Actions**, **Run workflow**) | `python extract.py` sur les vraies sources ; le résultat, les journaux et les fichiers bruts sont gardés en pièce jointe du run |

Le job `tests` prouve à chaque push que le projet s'installe et tourne sur une machine neuve. Le job `collecte` n'est pas planifié : il consomme des quotas (EODHD, BigQuery) et je le lance quand j'en ai besoin.

Secrets à créer pour la collecte (**Settings**, **Secrets and variables**, **Actions**, **New repository secret**) :

| Secret | Contenu | Sans ce secret |
|---|---|---|
| `EODHD_API_KEY` | clé EODHD (section 6.5) | jeton `demo` : seulement `AAPL.US` |
| `GCP_PROJECT` | identifiant du projet Google Cloud (section 6.6) | source big data en échec |
| `GCP_SA_KEY` | contenu JSON de la clé d'un compte de service Google Cloud avec les rôles « Utilisateur de job BigQuery » et « Lecteur de données BigQuery » | source big data ignorée, les 4 autres sont collectées |

Le job `tests` n'utilise aucun secret : sa base est jetable et son mot de passe n'en est pas un. La clé JSON du compte de service ne doit jamais être enregistrée dans le dépôt (`.gitignore`).
