# Grille d'autocontrôle C1 à C5 (épreuve E1)

Compagnon du rapport [`rapport_E1.md`](rapport_E1.md) : chaque critère de la grille est relié à sa preuve dans le dépôt.

Les intitulés reprennent les critères présentés en cours. La numérotation de C5 suit l'ordre des supports. Statut : « fait » si la preuve existe dans le dépôt ; « à compléter » si elle dépend d'une action qui me reste à faire (collecte réelle, mesures, push, cadrage).

| Critère | Preuve | Statut |
|---|---|---|
| C1.1 Projet présenté : acteurs, objectifs, environnements, contraintes, budget, organisation, planification | rapport, sections 1.1 à 1.4 | fait |
| C1.2 Spécifications techniques : outils, services externes, langages, disponibilité et accès | rapport, section 1.5 ; `requirements.txt`, `.env.example` | fait |
| C1.3 Périmètre complet jusqu'au jeu de données brutes final | rapport, section 1.6 ; format des données brutes dans `docs/backlog.md` | fait |
| C1.4 Le script fonctionne : toutes les données visées sont récupérées | `tests/test_extraction.py` ; bilan du journal de collecte | fait (collecte réelle du 19 novembre, 5 sources sur 5) |
| C1.5 Anatomie en six éléments | `extract.py`, commentaires 1 à 6 ; `sources/` | fait |
| C1.6 Versionné et accessible depuis GitHub | dépôt GitHub, `.gitignore` | fait (poussé sur GitHub, `main`) |
| C1.7 Les cinq natures de sources | `docs/fiche_sources.md`, `sources/` | fait |
| C2.1 Requêtes fonctionnelles | `sql/`, `docs/mesures_requetes.md` | fait (mesures du 19 novembre) |
| C2.2 Choix de sélection, filtrage, conditions et jointures documentés | `docs/requetes_sql.md`, rubriques « Choix » | fait |
| C2.3 Optimisations explicitées | `docs/requetes_sql.md`, rubriques « Optimisation » et « Mesure » ; comparaison C/D (avec et sans filtre de partition) | fait (GDELT : 400 Go → 0,19 Go ; DoltHub : 40,4 s → 0,24 s) |
| C3.1 Agrégation fonctionnelle : un seul jeu nettoyé et normalisé | `aggregate.py`, `aggregation/` ; vue `dataset_quotidien` ; `tests/test_regles.py`, `tests/test_chargement.py` | fait |
| C3.2 Script versionné | dépôt Git | fait (poussé sur GitHub, `main`) |
| C3.3 Documentation : dépendances, commandes, enchaînement, choix de nettoyage et de formats | `IMPORT.md`, `docs/regles_nettoyage.md` | fait |
| C4.1 Modélisation Merise | `docs/modele_donnees.md`, `docs/mcd.png`, `docs/mld.png` | fait |
| C4.2 Modèle physique intégré sans erreur | `db/schema.sql` | fait |
| C4.3 Base choisie au regard du modèle et des contraintes | `docs/modele_donnees.md`, section 6 | fait |
| C4.4 Installation reproductible, base et API | `README.md`, sections 5 à 7 ; job `tests` de `.github/workflows/pfe.yml` (installation rejouée à chaque push) | fait (rejoué sous Windows le 19 novembre) ; relecture par un binôme prévue avant le 4 décembre |
| C4.5 Script d'import fonctionnel | `aggregate.py`, `aggregation/chargement.py`, `tests/test_chargement.py` | fait |
| C4.6 Documentation de l'import à la racine, versionnée | `IMPORT.md` | fait (poussé sur GitHub, `main`) |
| C4.7 Dépendances et commandes documentées | `README.md`, `IMPORT.md` | fait |
| C4.8 Registre des traitements | `docs/rgpd.md`, section 2 | fait |
| C4.9 Procédures de tri rédigées | `docs/rgpd.md`, section 3 ; `db/purge_rgpd.py` | fait |
| C4.10 Traitements de conformité, mode et fréquence | `docs/rgpd.md`, section 4 ; planification dans le README, section 10 | fait |
| C5.1 Accès restreint par authentification ou autorisation | `api/securite.py`, `tests/test_api.py`, `docs/api.md` section 3 (routes publiques assumées : `/sante` et pages de documentation, sans donnée) | fait |
| C5.2 Récupération de l'ensemble des données nécessaires | `api/routes/`, `docs/api.md` section 2 | fait |
| C5.3 Documentation de tous les points de terminaison | `docs/openapi.json`, `docs/api.md` | fait |
| C5.4 Documentation des règles d'authentification et d'autorisation | `docs/api.md`, sections 3 et 4 | fait |
| C5.5 Respect d'un standard (OpenAPI) | `docs/openapi.json` (OpenAPI 3.1) | fait |
