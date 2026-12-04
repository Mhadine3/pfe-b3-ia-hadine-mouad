# Rapport professionnel E1 : collecte, stockage et mise à disposition des données

**Titre RNCP 37827, Développeur en intelligence artificielle, bloc 1 (C1 à C5)**
**Candidat** : HADINE Mouad, Bachelor 3 Développeur Data & IA, ECE Lyon
**Projet** : système de signaux de trading explicables par IA
**Version** : 1, pour la revue du 4 décembre 2026
**Dépôt** : https://github.com/Mhadine3/pfe-b3-ia-hadine-mouad (privé, enseignant invité)

Le rapport renvoie au dépôt, sans code. Le critère couvert est entre crochets ; la grille [`docs/grille_autocontrole.md`](grille_autocontrole.md) relie chaque critère à sa preuve.

## 1. Cadrage du projet

### 1.1 Acteurs et objectifs

Le commanditaire fictif, un média financier éducatif, veut chaque jour un signal d'achat ou de vente explicable sur des actions, des ETF et des valeurs de l'énergie (États-Unis, France, zone euro). Signal et trades simulés alimentent ses articles ; aucun ordre réel n'est passé. [C1.1]

Acteurs : le média, qui exprime le besoin et lit les données par l'API ; moi, seul responsable de la conception, du code et de la documentation ; les fournisseurs de données (EODHD, FRED, BCE, Wikipedia, DoltHub, Google pour GDELT). [C1.1]

Objectif du bloc 1 : collecter cinq sources de natures différentes, les agréger en un jeu unique, le stocker dans une base Merise conforme au RGPD et l'exposer par une API REST protégée. Le modèle XGBoost relève du bloc 2. [C1.1]

### 1.2 Environnements et contraintes

Je développe en local, avec PostgreSQL sur le même poste (PC portable Lenovo LOQ sous Windows, 24 Go de RAM). BigQuery est interrogé dans le cloud. Le code est versionné sur GitHub ; GitHub Actions rejoue l'installation et les tests à chaque push et lance la collecte à la demande. [C1.1]

Contraintes : coût nul (offres gratuites, plafond de volume sur BigQuery) ; reproductibilité (une machine vierge et le README suffisent, sous Windows, Linux et macOS) ; conditions d'usage des sources (robots.txt et User-Agent identifié pour Wikipedia, quota EODHD, citation de GDELT) ; aucune donnée personnelle collectée ; pas de fuite d'information (une donnée n'est utilisée qu'à partir de sa date de publication). [C1.1]

### 1.3 Budget

Budget logiciel nul : outils libres, sources gratuites, BigQuery maintenu dans l'offre gratuite (1 To par mois) par le plafond de volume. Matériel : mon poste personnel. Temps passé : environ 40 heures ; coût réel : 0 €. [C1.1]

### 1.4 Organisation et planification

Projet individuel, mené avec une méthode agile adaptée à une personne seule : neuf user stories, trois sprints, et pour chaque story une Definition of Done égale aux critères de la grille (`docs/backlog.md`). `AVANCEMENT.md` fait le point aux jalons. Je travaille sur un créneau hebdomadaire fixe et je suis l'avancement dans GitHub (commits par compétence, branche `bloc1`). [C1.1]

| Date | Jalon | Livrable |
|---|---|---|
| 25 septembre | validation du sujet | cinq sources, commanditaire |
| 19 octobre | collecte | fiche de sources, script d'extraction |
| 23 octobre | agrégation, modélisation | règles de nettoyage, MCD, MLD, registre RGPD |
| 30 octobre | base et API | base peuplée, API documentée |
| 27 novembre | point d'avancement | `AVANCEMENT.md` |
| 4 et 7 décembre | revue et oral blanc E1 | ce rapport |

Sprint 0, cadrage et extraction des 5 sources : 25 septembre → 14 octobre (premiers commits). Le 30 octobre : première version de l'agrégation, du modèle de données, de la base et d'une API sans authentification. Du 17 au 19 novembre : refonte pour couvrir tous les critères (collecte pérenne, Merise et RGPD, import idempotent, API protégée, documentation). Du 19 au 27 novembre : collecte réelle, mesures, test sous Windows et corrections, versionnés au fil de l'eau. Revue E1 le 4 décembre, oral blanc le 7 décembre. [C1.1]

### 1.5 Spécifications techniques

| Domaine | Choix |
|---|---|
| Langages | Python 3.10+ ; SQL en trois dialectes : MySQL (DoltHub), GoogleSQL (BigQuery), PostgreSQL |
| Bibliothèques | pandas, requests, BeautifulSoup et lxml, client BigQuery, psycopg, FastAPI, Pydantic, uvicorn, pytest |
| Outils | Git, GitHub, GitHub Actions, Graphviz, Google Cloud CLI |
| Services externes | EODHD (HTTPS, clé gratuite, quota quotidien) ; FRED et BCE (CSV sans compte, publication avec délai) ; Wikipedia (HTML public, structure susceptible de changer) ; DoltHub (API SQL publique, délai maximal par requête) ; BigQuery (compte Google Cloud, facturé au volume lu) |

Les secrets sont lus dans un `.env` jamais versionné ; `.env.example` décrit chaque variable sans valeur réelle. [C1.2]

### 1.6 Périmètre, jusqu'au jeu de données brutes final

Six tickers EODHD (États-Unis, Paris, Xetra, dont l'ETF énergie XLE), sept symboles US sur DoltHub, cinq séries FRED (VIX, WTI, Brent, gaz Henry Hub, taux de la Fed), l'inflation de la zone euro (BCE), la composition de trois indices (S&P 500, CAC 40, Euro Stoxx 50) et le sentiment GDELT de sept pays. Historique de prix depuis le 1er janvier 2021, fenêtre GDELT de 30 jours. [C1.3]

Le jeu brut final est un ensemble de CSV en UTF-8, un dossier par source, un fichier horodaté par exécution, jamais écrasé ; leurs colonnes sont fixées dans `docs/backlog.md` (« Format des données brutes »). Hors périmètre : modèle, signaux, ordres réels. [C1.3]

## 2. C1 : automatiser l'extraction

Une seule commande, documentée dans le README, lance la collecte des cinq sources. Le script suit l'anatomie exigée, repérée par des commentaires numérotés de 1 à 6 : lancement, initialisation (dépendances, `.env`, journal), une fonction par source, gestion des erreurs, bilan et code de sortie, sauvegarde horodatée. [C1.5]

Une source en échec est journalisée, les autres continuent. Cas testés sans réseau : quota ou délai dépassé, page modifiée, fichier absent ou mal formé, base injoignable, requête big data trop volumineuse (refusée avant exécution). Les secrets sont masqués. [C1.4] [C1.5]

Les cinq natures sont couvertes : REST (EODHD), fichier (FRED, BCE), scraping (Wikipedia), base de données (DoltHub, en SQL), big data (GDELT sur BigQuery). [C1.7]

Collecte réelle du 19 novembre 2026 (bilans des journaux `logs/extraction_*.log`) : EODHD 1 516 lignes pour 6 tickers (environ un an, limite du plan gratuit) ; FRED et BCE 65 167 lignes ; Wikipedia 593 valeurs ; DoltHub 10 337 lignes en 71 appels ; GDELT 217 lignes (jour × pays) sur 30 jours. Échecs constatés puis corrigés : jeton EODHD de démonstration (403 sur 5 tickers), délai dépassé sur DoltHub (requête réécrite, voir C2), identifiants Google absents. Chaque échec a été journalisé sans arrêter les autres sources. [C1.4]

Script, requêtes et configuration modèle sont versionnés ; données brutes et journaux en sont exclus. Le 19 novembre, le travail a été poussé sur la branche `bloc1` puis fusionné dans `main` (pull request n° 1), en conservant l'historique d'octobre. L'enseignant est invité sur le dépôt privé (vérifié le 19 novembre). [C1.6]

## 3. C2 : requêtes SQL documentées et optimisées

Deux requêtes, une par système et dans son langage, sont des fichiers de `sql/` lus par le code. Leur documentation suit le gabarit du cours : objectif, requête, choix, optimisation, mesure, résultat (`docs/requetes_sql.md`). [C2.1] [C2.2]

**DoltHub.** Objectif : le long historique des cours US. Choix : filtre par symboles et par jours, aucune jointure (l'univers est relié dans PostgreSQL). Optimisation : ma première requête filtrait une plage de dates sur la clé primaire (date, act_symbol) ; en collecte réelle, DoltHub coupait chaque appel. Mes mesures sur l'API ont montré qu'une plage d'une semaine prend 40 s pour un symbole, alors qu'une recherche par valeurs exactes de la clé prend 0,4 s par jour. La requête envoie donc la liste exacte des jours ouvrés et des symboles : un mois pour sept symboles répond en 5 s. S'y ajoutent des paquets d'un mois et la validation des paramètres. [C2.2] [C2.3]

**GDELT sur BigQuery.** Objectif : le ton quotidien de l'actualité par pays. Choix : cinq colonnes, sans noms d'acteurs ni URL ; filtre sur la date d'événement et les pays ; agrégation par jour et par pays. Optimisations : filtre sur la colonne de partition, dont la date est calculée et validée en Python puis écrite en littéral, car BigQuery n'élague les partitions qu'avec une expression constante ; projection des seules colonnes utiles ; agrégation côté serveur ; pas de `LIMIT` ; estimation gratuite avant exécution et plafond de facturation. [C2.2] [C2.3]

Les mesures sont produites par `tools/mesurer_requetes.py`, jamais écrites à la main. Pour GDELT, la même requête est estimée avec et sans filtre de partition : l'écart prouve l'élagage. Résultats du 19 novembre 2026 : sur DoltHub (XOM, une semaine), la version avec fonction sur la date dépasse le délai du serveur, la plage de dates prend 40 s et la requête par valeurs exactes 0,24 s, pour les mêmes 5 lignes (plus de 30 fois plus rapide sur chacun de mes lancements). Sur GDELT (table de 922 millions de lignes, 400 Go), `SELECT *` lit 400 Go, avec ou sans `LIMIT` ; les colonnes utiles sans filtre de partition, 33,1 Go ; la requête optimisée, 0,19 Go (0,6 % de la précédente) et renvoie 217 lignes en 2 à 3 s. [C2.1] [C2.3]

## 4. C3 : règles d'agrégation

Le script d'agrégation lit le dernier fichier brut de chaque source et enchaîne cinq étapes (brut, nettoyé, homogène, agrégé, final), une fonction et un fichier intermédiaire par étape. [C3.1]

Vingt et une règles, fonctions pures testées une par une, suppriment les entrées corrompues, les doublons et les valeurs incohérentes (prix négatif, bougie impossible), et homogénéisent dates ISO 8601, types, précisions et libellés (indices, tickers, secteurs GICS, pays). Une valeur obligatoire manquante supprime la ligne ; une valeur facultative reste vide : rien n'est inventé. [C3.1] [C3.3]

Chaque exécution produit l'impact de chaque règle (lignes avant, après, rejetées) et isole les rejets avec leur motif. Sur les données de test (`tests/fixtures`), qui contiennent chaque défaut, le jeu final compte 31 lignes. [C3.1]

Le script est versionné ; `IMPORT.md` et `docs/regles_nettoyage.md` donnent dépendances, commandes, enchaînement et, pour chaque règle, quoi, pourquoi, impact et fonction. [C3.2] [C3.3]

## 5. C4 : base de données et RGPD

La modélisation suit Merise : 21 règles de gestion, dictionnaire des données, MCD de 16 entités et 16 associations, MLD de 18 tables et 18 clés étrangères, puis MPD (`docs/modele_donnees.md`, `docs/mcd.png`, `docs/mld.png`). Le MLD est déduit par les règles de passage puis comparé au MPD, sans écart. [C4.1]

PostgreSQL est choisi au regard du modèle : fortement relationnel, quelques millions de lignes, partagé par l'import et l'API en lecture seule ; il offre index uniques partiels, vue matérialisée et insertion sans doublon. SQLite, MySQL, MongoDB, TimescaleDB et BigQuery sont écartés, chacun avec sa raison écrite. [C4.3]

Le MPD (`db/schema.sql`) crée la base sans erreur et peut être rejoué. L'import est idempotent : sur les données réelles du 19 novembre, le premier lancement écrit 21 372 lignes dans les tables et 11 346 dans la vue finale ; le second n'ajoute aucune ligne, tout est compté « déjà là », et seule la vue finale est recalculée. Chaque exécution est tracée dans un journal des chargements. La documentation est à la racine (`IMPORT.md`) et, avec le README, couvre dépendances, commandes et ordre. [C4.2] [C4.5] [C4.6] [C4.7]

L'installation (base et API) a été rejouée avec le seul README sur une copie vierge sous Linux. Le job `tests` de GitHub Actions la rejoue à chaque push sur une machine neuve : schéma, import deux fois, tests de l'API. Le 19 novembre, je l'ai rejouée sous Windows sur mon PC (Python 3.14, PostgreSQL 18) jusqu'à l'API sur les données réelles : `/dataset` renvoie les 11 346 lignes avec une clé lecteur, et 401 sans clé. Une relecture du README par un binôme, sur un second poste Windows, est prévue avant l'oral blanc du 7 décembre. [C4.4]

Le registre (`docs/rgpd.md`) décrit trois traitements avec finalité, base légale, données, personnes, destinataires, transferts, conservation et sécurité. Les données métier ne concernent aucune personne physique, justifié source par source ; le journal de l'API n'écrit qu'une IP tronquée, traitée comme donnée personnelle. [C4.8]

Huit procédures de tri précisent quoi, quand, comment, par qui et à quel rythme : fichiers bruts et intermédiaires après 90 jours, journaux de l'API après 180 jours, journal des chargements après 12 mois, contrôle des colonnes, demandes d'accès ou d'effacement, rotation des secrets, contrôle du dépôt. [C4.9] Les traitements automatisés sont réunis dans un script de purge avec mode simulation, à planifier chaque nuit (cron ou Planificateur de tâches) ; les traitements manuels ont leur fréquence écrite. [C4.10]

## 6. C5 : API REST

L'API (FastAPI) ne fait que lire : rôle limité à la lecture, session en lecture seule. Ses 18 routes servent référentiels, actifs, cours, indicateurs, sentiment, table finale et, pour le bloc 2, signaux et trades. Les listes sont paginées et filtrables. [C5.2]

L'accès exige une clé d'API dans un en-tête : 401 sans clé, 403 avec une clé de lecteur sur une route d'administration. Sont publiques, par choix, la route de santé et les pages de documentation (`/docs`, `/redoc`, `/openapi.json`) : elles n'exposent aucune donnée. Le serveur ne garde que l'empreinte des clés. La clé d'API est préférée à JWT et OAuth2, faits pour des utilisateurs humains ou des services tiers. [C5.1]

La documentation suit OpenAPI 3.1, complétée d'exemples et de codes d'erreur, exportée dans `docs/openapi.json` ; `docs/api.md` décrit routes, authentification, autorisation et création des clés. [C5.3] [C5.4] [C5.5]

OWASP API Top 10 : autorisation par profil, pagination bornée, limitation de débit, champs déclarés, requêtes paramétrées, erreurs sans détail technique, en-têtes de sécurité, CORS fermé. [C5.1]

## 7. Exigences transverses

- **Versionnement** : scripts, requêtes, configuration modèle et documentation dans Git ; secrets, données et journaux exclus. [C1.6] [C3.2]
- **Éco-conception** : requêtes BigQuery minimales ; table finale calculée une fois par import ; pagination. [C2.3]
- **Accessibilité** : Markdown structuré (titres, tableaux à en-têtes), schémas avec texte alternatif et version SVG. [C4.1]
