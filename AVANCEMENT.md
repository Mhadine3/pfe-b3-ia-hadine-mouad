# Avancement : jalon du 27 novembre 2026

Projet : système de signaux de trading explicables par IA. Bloc 1, épreuve E1 (C1 à C5).
Auteur : HADINE Mouad. État au 4 décembre 2026.

En résumé : la chaîne tourne de bout en bout sur les données de test (agrégation, base, API). Le dépôt est poussé sur GitHub et les tests y passent à chaque push. La collecte réelle des 5 sources est faite (19 novembre), les requêtes sont mesurées, et les données réelles sont importées dans PostgreSQL et servies par l'API sous Windows.

## Fait

J'ai vérifié chaque point par une commande ou un test, avec Python 3.13 et PostgreSQL 16 sous Linux.

| Compétence | Fait | Vérification |
|---|---|---|
| C1 | Collecte pérenne des 5 sources : une commande, anatomie en six éléments, fichiers bruts horodatés jamais écrasés, journal et code de sortie | 20 tests sans réseau (`tests/test_extraction.py`) ; source en panne journalisée, les autres continuent |
| C2 | Requêtes DoltHub (SQL) et GDELT (GoogleSQL) dans `sql/`, documentées selon le gabarit ; script de mesure prêt | tests : requête lue dans `sql/`, paramètres validés, partition filtrée, pas de `SELECT *`, refus au-delà du seuil |
| C3 | Chaîne d'agrégation en 5 étapes, 21 règles, impacts écrits à chaque exécution | `python aggregate.py` sur les données de test : 7 traitements en succès, 31 lignes dans `dataset_quotidien` |
| C4 | Merise (21 règles de gestion, MCD 16 entités, MLD 18 tables), MPD rejouable, import idempotent, registre RGPD et procédures de tri, purge planifiable | second passage : 0 ligne écrite ; MLD comparé au MPD sans écart ; purge testée en `--dry-run` puis appliquée sur des fichiers de test |
| C5 | API en lecture seule, 18 routes, clé d'API, profils lecteur et admin, OpenAPI 3.1, mesures OWASP | `uvicorn` + `curl` : 200, 401, 403, 404, 422, 400 obtenus comme documenté |
| Tous | README réécrit, rejoué sur une copie vierge du dépôt ; rapport E1 version 1 (`docs/rapport_E1.md`) ; GitHub Actions rejoue l'installation et les tests à chaque push | tous les tests réussis avec une base de test ; sans base, les tests qui en ont besoin sont ignorés |
| Versionnement | 19 novembre : travail poussé sur la branche `bloc1`, puis fusionné dans `main` (pull request n° 1). L'historique du 14 et du 30 octobre est conservé | GitHub Actions : job `tests` réussi sur `bloc1` et sur `main` |
| Tests sur mon PC | `python -m pytest` sous Windows (Python 3.14) | 90 tests réussis, 48 ignorés (ceux qui ont besoin d'une base de test) |
| Collecte réelle (19 novembre) | `python extract.py` avec mes accès, 5 sources sur 5 | FRED et BCE : 65 167 lignes (5 séries FRED + inflation zone euro) ; Wikipedia : 593 valeurs (S&P 500 : 503, CAC 40 : 40, Euro Stoxx 50 : 50) ; EODHD : 1 516 lignes pour les 6 tickers (environ un an d'historique, limite du plan gratuit) ; DoltHub : 10 337 lignes en 71 appels ; GDELT : 217 lignes (jour × pays), 0,19 Go scannés sur une table de 922 millions de lignes (400 Go) |
| C2, DoltHub | En collecte réelle, DoltHub coupait chaque appel (délai du serveur). J'ai mesuré l'API : une plage d'une semaine prend 40 s pour un symbole, une recherche par valeurs exactes de la clé 0,4 s par jour. Nouvelle requête : liste exacte des jours ouvrés et des symboles, un mois par appel | un mois pour 7 symboles : 5,3 s, 133 lignes ; détail dans `docs/requetes_sql.md` |
| Import réel (19 novembre) | `python aggregate.py` deux fois, sous Windows, PostgreSQL 18 | 1er lancement : 21 372 lignes écrites dans les tables, 11 346 dans `dataset_quotidien` ; 2e lancement : 0 nouvelle ligne (tout « déjà là ») |
| API sur les données réelles (19 novembre) | `uvicorn api.main:app`, rôle `api_lecture`, clés lecteur et admin | `/dataset` avec la clé lecteur : 200, total 11 346 ; sans clé : 401 |
| C2, mesures | `python tools/mesurer_requetes.py` (19 novembre) | DoltHub, XOM sur une semaine : fonction sur la date = délai dépassé, plage = 40,4 s, valeurs exactes = 0,24 s. GDELT : `SELECT *` 400 Go (avec ou sans `LIMIT`), colonnes utiles 33,1 Go, requête optimisée 0,19 Go (0,6 % : élagage des partitions prouvé) |

## Bloque

| Point | Effet | Ce que je fais pour débloquer |
|---|---|---|
| EODHD gratuit : environ un an d'historique seulement | historique court pour Paris et Xetra (les actions US ont le long historique de DoltHub) | je le documente comme une limite ; plan payant hors budget |
| Veille : pas d'entrée du 19 octobre au 16 novembre. Rattrapage honnête rédigé le 17 novembre (5 lectures datées), sans antidater | la récurrence hebdomadaire (C6, bloc 2) a un trou sur cinq semaines | je reprends une entrée chaque semaine à partir du 23 novembre |
| Rapport E1 : relecture du README par un binôme pas encore faite (écrit tel quel dans le rapport, plus de balise) | C4.4 renforcé par un regard extérieur | relecture en binôme avant l'oral du 7 décembre |
| README rejoué sous Windows sur mon seul PC | un second poste confirmerait C4.4 | je le fais rejouer par un binôme |

## Changé depuis le 14 octobre

- **Extraction** : le script affichait 10 lignes par source ; il collecte maintenant les données complètes et les sauvegarde. L'ancien comportement reste disponible avec `--apercu`.
- **Requêtes** : sorties du code Python, versionnées dans `sql/` et paramétrées.
- **GDELT** : 5 colonnes lues au lieu de 8, agrégation par jour et par pays côté BigQuery, fenêtre de 30 jours au lieu de 3. Les URL d'articles ne sont plus lues.
- **Nouveau** : agrégation (`aggregate.py`, `aggregation/`), base PostgreSQL (`db/`), API (`api/`), RGPD (`docs/rgpd.md`, `db/purge_rgpd.py`), tests et données de test (`tests/`), documentation (`docs/`, `IMPORT.md`).
- **API protégée** : je l'avais annoncée sans authentification ; elle demande maintenant une clé d'API, sauf `/sante` et les pages de documentation (`/docs`, `/redoc`, `/openapi.json`), qui ne contiennent aucune donnée.
- **Modèle de données** : 16 entités et 18 tables (dont les tables des modèles, signaux et trades du bloc 2), au lieu des chiffres provisoires que j'avais annoncés.
- **Corrections après ma vérification critère par critère** (17 novembre) :
  - les commandes `psql "$DATABASE_URL"` ne marchaient pas : la variable n'existe que dans `.env`, pas dans le terminal. Remplacées par `psql -h localhost -U postgres -d pfe_signaux` ;
  - les tests de l'API échouaient sur un serveur à mot de passe : variable `TEST_DATABASE_URL_API` ajoutée et documentée ;
  - `TEST_DATABASE_URL` écrit dans `.env` n'était pas lu quand on lançait `tests/test_chargement.py` seul : ajout de `tests/conftest.py`, qui lit le `.env` avant les tests ;
  - la purge RGPD traite aussi `data/etapes/`, qui contient des copies des fichiers bruts (règle des 90 jours) ;
  - le registre RGPD indique que l'API ne journalise qu'une IP tronquée (/24) ;
  - texte alternatif ajouté aux schémas MCD et MLD ; propriétés calculées marquées « (calc) » sur le MCD ;
  - GDELT : la date de début est écrite en littéral constant dans le filtre `_PARTITIONTIME`, condition pour que BigQuery élague les partitions ; la mesure compare la requête avec et sans ce filtre ;
  - DoltHub : je présente le filtre sur la clé primaire comme l'optimisation principale ; nommer les colonnes reste une bonne pratique, sans gain annoncé ;
  - fiche de sources alignée sur les 6 séries réellement collectées (pas de taux BCE ni de gaz européen) ;
  - GitHub Actions : tests à chaque push sur `main` et `bloc1`, collecte à la demande seulement ;
  - purge RGPD : journal mensuel `logs/purge_rgpd_AAAA-MM.log`, pour qu'il soit lui aussi purgé.

## Prévu

| Échéance | Action |
|---|---|
| avant le 27 novembre | mise à jour de ce fichier et de la grille d'autocontrôle : fait le 27 novembre. Relecture du README par un binôme et vérification de la longueur du rapport en PDF : reportées au 4 décembre |
| du 27 novembre au 4 décembre | dernière balise du rapport E1 remplacée et rapport raccourci à 5 pages en PDF (`docs/rapport_E1.pdf`) : fait le 4 décembre. Relecture croisée faite par Rania Ameur le 4 décembre 2026 (26/28 critères trouvés, C4.1 et C5.1 corrigés en version 2) |
| 4 décembre, séance 6 | rapport E1 version 1 dans `docs/` ; base créée depuis le MPD, données réelles importées ; API protégée et documentée |
| du 4 au 7 décembre | corrections après relecture en binôme ; préparation de l'oral blanc (15 minutes, démonstration de la chaîne) |
| 7 décembre | oral blanc E1 |
| ensuite | veille chaque semaine ; bloc 2 en janvier (modèle, signaux) |
