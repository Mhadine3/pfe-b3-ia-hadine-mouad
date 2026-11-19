# Avancement : jalon du 27 novembre 2026

Projet : système de signaux de trading explicables par IA. Bloc 1, épreuve E1 (C1 à C5).
Auteur : HADINE Mouad. État au 17 novembre 2026, mis à jour avant le 27.

En résumé : j'ai fait tourner la chaîne de bout en bout sur les données de test (`tests/fixtures`) : agrégation, base et API ; la collecte est vérifiée par des tests sans réseau. Il me reste à lancer la collecte réelle avec mes accès, à mesurer les requêtes, et à pousser le dépôt sur GitHub.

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

## Bloque

| Point | Effet | Ce que je fais pour débloquer |
|---|---|---|
| Je n'ai pas encore lancé la collecte réelle : la chaîne n'a tourné que sur les données de test (`tests/fixtures`) | C1.4 non prouvé ; aucun volume réel dans le rapport | je lance `python extract.py` sur ma machine avec mes clés EODHD et Google Cloud, je garde le journal et je reporte les volumes |
| `docs/mesures_requetes.md` est vide | C2.1 et C2.3 : les mesures avant/après sont exigées | je lance `python tools/mesurer_requetes.py` (ou `--sans-execution` pour rester gratuit sur BigQuery) et je versionne le fichier tel quel |
| Veille : pas d'entrée du 19 octobre au 16 novembre. Rattrapage honnête rédigé le 17 novembre (5 lectures datées), sans antidater | la récurrence hebdomadaire (C6, bloc 2) a un trou sur cinq semaines | je reprends une entrée chaque semaine à partir du 23 novembre |
| Aucun commit depuis le 14 octobre | C1.6, C3.2 et C4.6 non prouvés ; le dépôt est lu le 27 novembre | je configure Git à mon nom, je commite par étapes, je pousse sur GitHub et je vérifie l'invitation de l'enseignant |
| Rapport E1 : cadrage complété le 17 novembre (dépôt, machine, budget, organisation, sprints) ; restent 4 balises qui dépendent de la collecte, des mesures, du push et du test Windows | C1.4, C1.6, C2, C4.4 à prouver | je remplis ces balises dès que chaque action est faite |
| Procédure Windows écrite mais pas encore rejouée sur un vrai poste Windows | C4.4 : risque au test du README | je la fais rejouer par un binôme sous Windows |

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
| avant le 27 novembre | collecte réelle et mesures ; commit et push ; mise à jour de ce fichier |
| du 27 novembre au 4 décembre | compléter les balises du rapport E1 avec mes chiffres réels ; test du README par un binôme sous Windows ; corriger ce qu'il révèle |
| 4 décembre, séance 6 | rapport E1 version 1 dans `docs/` ; base créée depuis le MPD, données réelles importées ; API protégée et documentée |
| du 4 au 7 décembre | corrections après relecture en binôme ; préparation de l'oral blanc (15 minutes, démonstration de la chaîne) |
| 7 décembre | oral blanc E1 |
| ensuite | veille chaque semaine ; bloc 2 en janvier (modèle, signaux) |
