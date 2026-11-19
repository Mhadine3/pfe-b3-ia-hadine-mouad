# Backlog produit : bloc 1 (RNCP 37827, épreuve E1)

Projet individuel. Je le mène avec une méthode agile adaptée à une personne seule : je tiens moi-même le backlog, je découpe le travail en user stories écrites du point de vue du commanditaire, et je le livre en trois sprints. La Definition of Done (DoD) de chaque story reprend les critères officiels de la grille : une story n'est finie que si 100 % de ses critères le sont. À la fin de chaque sprint, je fais un bilan (livré, reste ouvert) et je mets à jour `AVANCEMENT.md`.

## Sprints

| Sprint | Objectif | Stories |
|---|---|---|
| 1 | Collecte pérenne et modèle de données | US1, US2, US3, US4 |
| 2 | Données agrégées en base, exposées par l'API | US5, US6, US7 |
| 3 | Documentation, vérification critère par critère, corrections | US8, US9 |

## User stories

**US1 · C1 · Collecte pérenne.** En tant que média, je veux que la collecte se relance en une commande, sur n'importe quelle machine, pour disposer chaque jour des données brutes.
DoD : point de lancement unique documenté ; initialisation (dépendances, .env, journal) ; une fonction par source ; erreurs prévues et imprévues journalisées, les autres sources continuent ; bilan journalisé et code de sortie ; données brutes horodatées dans data/raw, jamais écrasées ; les 5 natures de sources ; versionné sur GitHub.

**US2 · C2 · Requêtes documentées et optimisées.** En tant que média, je veux des requêtes sobres et expliquées, pour que la collecte reste gratuite et rapide.
DoD : requêtes DoltHub (SQL) et GDELT (GoogleSQL) en fichiers .sql versionnés, documentées selon le gabarit : objectif, requête, choix, optimisation, mesure avant/après, résultat.

**US3 · C4 · Modèle Merise.** En tant que média, je veux une base dont la structure suit les règles du métier, pour que les données restent cohérentes.
DoD : règles de gestion, MCD (entités, associations, cardinalités, sans clé étrangère), MLD, MPD (script SQL PostgreSQL : types, contraintes, index) ; choix du SGBD justifié et alternatives écartées.

**US4 · C4 · RGPD.** En tant que média, je veux savoir quelles données sont conservées et combien de temps, pour être en règle.
DoD : registre des traitements (finalité, données, personnes, destinataires, conservation, sécurité) ; procédures de tri (quoi, quand, comment, par qui, à quel rythme) ; traitements de conformité avec leur mode et leur fréquence ; absence de données personnelles justifiée par écrit.

**US5 · C3 · Agrégation.** En tant que média, je veux un seul jeu de données propre et homogène, pour que le modèle apprenne sur des données fiables.
DoD : chaîne brut → nettoyé → homogène → agrégé → final, une étape par fonction, fichier intermédiaire par étape ; doublons, entrées corrompues, dates ISO 8601, unités et types, libellés, valeurs manquantes ; journal des règles (règle, pourquoi, impact avant/après, où), impacts produits par le script à chaque exécution ; versionné.

**US6 · C4 · Base et import.** En tant que média, je veux que les données agrégées soient importées sans doublon, même si l'import est relancé.
DoD : base créée depuis le MPD sans erreur ; import idempotent (relancé deux fois, aucune ligne en double) ; documentation à la racine (dépendances, commandes, ordre).

**US7 · C5 · API REST.** En tant que média, je veux lire les données par une API protégée et documentée.
DoD : accès restreint par authentification (401 sans clé, 403 droits insuffisants) ; toutes les données nécessaires récupérables ; pagination ; documentation OpenAPI complète (tous les points, schémas, sécurité, exemples, codes d'erreur).

**US8 · C4 · Installation reproductible.** En tant que jury ou nouvel utilisateur, je veux installer base et API avec le seul README, sur une machine vierge.
DoD : une machine vierge + le README = un système base + API qui répond ; vérifié à chaque push par GitHub Actions (job `tests`).

**US9 · Jalons et rapport.** En tant qu'étudiant, je dois rendre mes jalons à temps.
DoD : `AVANCEMENT.md` (fait, bloque, changé, prévu) pour le 27 novembre ; rapport E1 v1 (2 à 5 pages) dans docs/ pour le 4 décembre ; chaque critère relié à sa preuve (`docs/grille_autocontrole.md`).

## Format des données brutes

Données brutes : `data/raw/<source>/<AAAAMMJJTHHMMSS>_<nom>.csv`, UTF-8, jamais écrasées (un nouveau fichier par exécution). Sources : `eodhd`, `fred`, `bce`, `wikipedia`, `dolthub`, `gdelt`. Ce format est le point de rencontre entre la collecte (`extract.py`) et l'agrégation (`aggregate.py`).

| Fichier brut | Colonnes |
|---|---|
| eodhd/…_eod.csv | ticker, date, open, high, low, close, adjusted_close, volume |
| fred/…_<SERIE>.csv | CSV FRED tel que téléchargé (colonne date + colonne série) |
| bce/…_hicp.csv | CSV BCE tel que téléchargé (TIME_PERIOD, OBS_VALUE, …) |
| wikipedia/…_composition.csv | indice, ticker, entreprise, secteur |
| dolthub/…_ohlcv.csv | date, act_symbol, open, high, low, close, volume |
| gdelt/…_sentiment.csv | jour, pays, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen |

Base : PostgreSQL 15+, schéma dans `db/schema.sql`, connexion par `DATABASE_URL` dans `.env`.

## Bilan des sprints

État au 17 novembre 2026.

| Sprint | Livré | Reste ouvert |
|---|---|---|
| 1 · Collecte et modèle | US1 : collecte des 5 sources (`extract.py`, `sources/`), anatomie en six éléments, sauvegarde horodatée, tests sans réseau. US2 : requêtes DoltHub et GDELT dans `sql/`, documentées (`docs/requetes_sql.md`), script de mesure (`tools/mesurer_requetes.py`). US3 : règles de gestion, MCD, MLD, MPD (`docs/modele_donnees.md`, `db/schema.sql`), choix de PostgreSQL. US4 : registre, procédures de tri, script de purge (`docs/rgpd.md`, `db/purge_rgpd.py`) | première collecte réelle et mesures avant/après ; commits et push |
| 2 · Base et API | US5 : chaîne d'agrégation en 5 étapes, 21 règles, impacts produits à chaque exécution (`aggregation/`, `docs/regles_nettoyage.md`). US6 : import idempotent vérifié par deux passages (`IMPORT.md`, `tests/test_chargement.py`). US7 : API en lecture seule, 18 routes, clé d'API et deux profils, OpenAPI 3.1 (`api/`, `docs/api.md`, `docs/openapi.json`) | aucun |
| 3 · Documentation et corrections | US8 : README rejoué sur une copie vierge (Linux) ; job GitHub Actions qui rejoue l'installation à chaque push. US9 : `AVANCEMENT.md`, rapport E1 version 1, grille d'autocontrôle. Corrections après ma vérification critère par critère : filtre de partition GDELT en littéral constant, fiche de sources alignée sur le code, routes de documentation publiques assumées et documentées, journal de purge mensuel | test du README sous Windows ; parties du rapport marquées `[À COMPLÉTER : …]` |
