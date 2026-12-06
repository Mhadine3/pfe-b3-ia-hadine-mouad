# Rapport professionnel E1 : collecte, stockage et mise à disposition des données

**Titre RNCP 37827, Développeur en intelligence artificielle, bloc 1 (C1 à C5)**
**Candidat** : HADINE Mouad, Bachelor 3 Développeur Data & IA, ECE Lyon
**Projet** : système de signaux de trading explicables par IA
**Version** : 2, après la revue croisée du 4 décembre 2026
**Dépôt** : https://github.com/Mhadine3/pfe-b3-ia-hadine-mouad (privé, enseignant invité)

Le rapport renvoie au dépôt, sans code. Le critère couvert est entre crochets ; la grille [`docs/grille_autocontrole.md`](grille_autocontrole.md) relie chaque critère à sa preuve. Relecture croisée faite par Rania Ameur le 4 décembre 2026 avec la grille officielle : 26 critères trouvés sur 28, les 2 à préciser (C4.1, C5.1) sont corrigés dans cette version.

## 1. Cadrage du projet

**Acteurs et objectifs.** Le commanditaire fictif, un média financier éducatif, veut chaque jour un signal d'achat ou de vente explicable sur des actions, des ETF et des valeurs de l'énergie (États-Unis, France, zone euro). Signal et trades simulés alimentent ses articles ; aucun ordre réel n'est passé. Acteurs : le média, qui exprime le besoin et lit les données par l'API ; moi, seul responsable de la conception, du code et de la documentation ; les fournisseurs des cinq sources. Objectif du bloc 1 : collecter cinq sources de natures différentes, les agréger en un jeu unique, le stocker dans une base Merise conforme au RGPD et l'exposer par une API REST protégée. Le modèle XGBoost relève du bloc 2. [C1.1]

**Environnements, contraintes et budget.** Je développe en local, avec PostgreSQL sur le même poste (PC portable sous Windows) ; BigQuery est interrogé dans le cloud. Contraintes : coût nul ; reproductibilité (une machine vierge et le README suffisent, sous Windows, Linux et macOS) ; conditions d'usage des sources (robots.txt et User-Agent identifié pour Wikipedia, quota EODHD, citation de GDELT) ; aucune donnée personnelle collectée ; pas de fuite d'information (une donnée n'est utilisée qu'à partir de sa date de publication). Budget logiciel nul : outils libres, sources gratuites, BigQuery maintenu dans l'offre gratuite (1 To par mois) par un plafond de volume. Temps passé : environ 40 heures ; coût réel : 0 €. [C1.1]

**Organisation et planification.** Projet individuel, méthode agile adaptée à une personne seule : neuf user stories, trois sprints, une Definition of Done égale aux critères de la grille (`docs/backlog.md`). `AVANCEMENT.md` fait le point aux jalons ; l'avancement est suivi dans GitHub (commits par compétence). [C1.1]

| Date | Jalon | Livrable |
|---|---|---|
| 25 sept. → 14 oct. | sujet, cadrage, extraction | cinq sources, script d'extraction |
| 19 et 23 octobre | collecte ; agrégation, modélisation | fiche de sources ; règles, MCD, MLD, RGPD |
| 30 octobre | base et API | base peuplée, API documentée, sans authentification |
| 17 → 27 novembre | refonte, collecte réelle, mesures | critères couverts, test sous Windows, `AVANCEMENT.md` |
| 4 et 7 décembre | revue croisée, oral blanc E1 | ce rapport |

**Spécifications techniques.** Langages : Python 3.10+ ; SQL en trois dialectes, MySQL (DoltHub), GoogleSQL (BigQuery), PostgreSQL. Bibliothèques : pandas, requests, BeautifulSoup et lxml, client BigQuery, psycopg, FastAPI, Pydantic, uvicorn, pytest. Outils : Git, GitHub, GitHub Actions, Graphviz, Google Cloud CLI. Services externes : EODHD (clé gratuite, quota quotidien) ; FRED et BCE (CSV sans compte) ; Wikipedia (HTML public, structure changeante) ; DoltHub (API SQL publique, délai maximal par requête) ; BigQuery (compte Google Cloud, facturé au volume lu). Les secrets sont lus dans un `.env` jamais versionné ; `.env.example` décrit chaque variable sans valeur réelle. [C1.2]

**Périmètre, jusqu'au jeu de données brutes final.** Six tickers EODHD (États-Unis, Paris, Xetra, dont l'ETF énergie XLE), sept symboles US sur DoltHub, cinq séries FRED (VIX, WTI, Brent, gaz Henry Hub, taux de la Fed), l'inflation de la zone euro (BCE), la composition de trois indices (S&P 500, CAC 40, Euro Stoxx 50) et le sentiment GDELT de sept pays ; prix depuis le 1er janvier 2021, GDELT sur 30 jours. Le jeu brut final : des CSV en UTF-8, un dossier par source, un fichier horodaté par exécution, jamais écrasé ; colonnes fixées dans `docs/backlog.md`. Hors périmètre : modèle, signaux, ordres réels. [C1.3]

## 2. C1 : automatiser l'extraction

Une seule commande, documentée dans le README, lance la collecte des cinq sources. Le script suit l'anatomie exigée (commentaires numérotés de 1 à 6) : lancement, initialisation (dépendances, `.env`, journal), une fonction par source, gestion des erreurs, bilan et code de sortie, sauvegarde horodatée. [C1.5] Une source en échec est journalisée, les autres continuent. Cas testés sans réseau : quota ou délai dépassé, page modifiée, fichier absent ou mal formé, base injoignable, requête big data trop volumineuse (refusée avant exécution). Les secrets sont masqués. [C1.4] [C1.5] Les cinq natures sont couvertes : REST (EODHD), fichier (FRED, BCE), scraping (Wikipedia), base de données (DoltHub, en SQL), big data (GDELT sur BigQuery). [C1.7]

Collecte réelle du 19 novembre 2026 : EODHD 1 516 lignes pour 6 tickers (environ un an, limite du plan gratuit) ; FRED et BCE 65 167 lignes ; Wikipedia 593 valeurs ; DoltHub 10 337 lignes en 71 appels ; GDELT 217 lignes (jour × pays) sur 30 jours. Échecs constatés puis corrigés : jeton EODHD de démonstration, délai dépassé sur DoltHub (voir C2), identifiants Google absents. [C1.4] Le 19 novembre, le travail a été poussé sur la branche `bloc1` puis fusionné dans `main` (pull request n° 1) ; l'enseignant est invité sur le dépôt privé (vérifié le 19 novembre). [C1.6]

## 3. C2 : requêtes SQL documentées et optimisées

Deux requêtes, une par système et dans son langage, sont des fichiers de `sql/` lus par le code, documentés selon le gabarit du cours : objectif, requête, choix, optimisation, mesure, résultat (`docs/requetes_sql.md`). [C2.1] [C2.2]

**DoltHub.** Objectif : le long historique des cours US. Choix : filtre par symboles et par jours, aucune jointure (l'univers est relié dans PostgreSQL). Optimisation : filtrée sur une plage de dates de la clé primaire (date, act_symbol), ma première requête était coupée par DoltHub à chaque appel ; elle envoie désormais la liste exacte des jours ouvrés et des symboles : un mois pour sept symboles répond en 5 s. [C2.2] [C2.3]

**GDELT sur BigQuery.** Objectif : le ton quotidien de l'actualité par pays. Choix : cinq colonnes, sans noms d'acteurs ni URL ; filtre sur la date d'événement et les pays ; agrégation par jour et par pays. Optimisations : filtre sur la colonne de partition, dont la date est validée en Python puis écrite en littéral, car BigQuery n'élague les partitions qu'avec une expression constante ; projection des seules colonnes utiles ; agrégation côté serveur ; estimation gratuite avant exécution et plafond de facturation. [C2.2] [C2.3]

Mesures produites par `tools/mesurer_requetes.py`, le 19 novembre 2026 : sur DoltHub (XOM, une semaine), la plage de dates prend 40 s et la requête par valeurs exactes 0,24 s, pour les mêmes 5 lignes. Sur GDELT (table de 922 millions de lignes, 400 Go), `SELECT *` lit 400 Go, avec ou sans `LIMIT` ; les colonnes utiles sans filtre de partition, 33,1 Go ; la requête optimisée, 0,19 Go (0,6 % de la précédente) et renvoie 217 lignes en 2 à 3 s. [C2.1] [C2.3]

## 4. C3 : règles d'agrégation

Le script d'agrégation lit le dernier fichier brut de chaque source et enchaîne cinq étapes (brut, nettoyé, homogène, agrégé, final). Chaque exécution produit l'impact de chaque règle (lignes avant, après, rejetées) et isole les rejets avec leur motif. [C3.1] Vingt et une règles, fonctions pures testées une par une, suppriment les entrées corrompues, les doublons et les valeurs incohérentes, et homogénéisent dates ISO 8601, types, précisions et libellés. Une valeur obligatoire manquante supprime la ligne ; une valeur facultative reste vide : rien n'est inventé. [C3.1] [C3.3] Le script est versionné ; `IMPORT.md` et `docs/regles_nettoyage.md` donnent dépendances, commandes, enchaînement et, pour chaque règle, quoi, pourquoi, impact et fonction. [C3.2] [C3.3]

## 5. C4 : base de données et RGPD

La modélisation suit Merise (`docs/modele_donnees.md`) : 21 règles de gestion, dictionnaire des données, MCD de 16 entités et 16 associations, MLD, puis MPD. Formalisme du MCD : chaque entité a un identifiant souligné ; chaque association est nommée par un verbe et relie deux entités ; ses cardinalités (minimum, maximum) sont écrites côté entité ; le MCD ne contient aucune clé étrangère. Règles de passage au MLD : une entité devient une table, son identifiant la clé primaire ; une association avec une patte x,1 devient une clé étrangère du côté x,1 (14 associations ; pour 0,1, une clé pouvant être vide, ex. `actif.code_secteur`) ; une association x,n – x,n devient une table à clé composée, ses propriétés des colonnes. Ainsi APPARTENIR (ACTIF 0,n – INDICE 1,n, propriétés date_debut et date_fin) devient `composition_indice` (code_indice, id_actif, date_debut), et REJETER devient `rejet_chargement`. Résultat : 18 tables et 18 clés étrangères (14 + 2 × 2), comparées au MPD par script, sans écart. [C4.1]

![Figure 1 : MCD réduit (6 entités sur 16, identifiants seuls). MCD complet : docs/mcd.png ; MLD : docs/mld.png.](mcd_reduit.png){width=15cm}

PostgreSQL est choisi au regard du modèle : fortement relationnel, quelques millions de lignes, partagé par l'import et l'API en lecture seule. SQLite, MySQL, MongoDB, TimescaleDB et BigQuery sont écartés, chacun avec sa raison écrite. [C4.3] Le MPD (`db/schema.sql`) crée la base sans erreur et peut être rejoué. L'import est idempotent : sur les données réelles du 19 novembre, le premier lancement écrit 21 372 lignes dans les tables et 11 346 dans la vue finale ; le second n'ajoute aucune ligne. `IMPORT.md` et le README donnent dépendances, commandes et ordre. [C4.2] [C4.5] [C4.6] [C4.7]

L'installation (base et API) a été rejouée avec le seul README sur une copie vierge sous Linux ; le job `tests` de GitHub Actions la rejoue à chaque push sur une machine neuve (schéma, import deux fois, tests de l'API). Le 19 novembre, je l'ai rejouée sous Windows (Python 3.14, PostgreSQL 18) jusqu'à l'API sur les données réelles : `/dataset` renvoie les 11 346 lignes avec une clé lecteur, et 401 sans clé. Installation rejouée depuis un clone neuf en suivant le README : dépendances installées, 138 tests passent. [C4.4]

Le registre (`docs/rgpd.md`) décrit trois traitements. Les données métier ne concernent aucune personne physique ; le journal de l'API n'écrit qu'une IP tronquée, traitée comme donnée personnelle. [C4.8] Huit procédures de tri précisent quoi, quand, comment, par qui et à quel rythme : fichiers bruts et intermédiaires après 90 jours, journaux de l'API après 180 jours, journal des chargements après 12 mois, contrôle des colonnes, demandes d'accès ou d'effacement, rotation des secrets, contrôle du dépôt. [C4.9] Les traitements automatisés sont réunis dans un script de purge avec mode simulation, à planifier chaque nuit (cron ou Planificateur de tâches) ; les traitements manuels ont leur fréquence écrite. [C4.10]

## 6. C5 : API REST

L'API (FastAPI) ne fait que lire : rôle et session en lecture seule. Ses 18 routes sont toutes en GET ; les listes sont paginées et filtrables. [C5.1] [C5.5]

| Routes | Rôle | Clé requise |
|------------------------|------------------|---------|
| `/sante` | état de la base, fraîcheur des données | aucune |
| `/moi` | profil et nom de la clé envoyée | lecteur |
| `/marches`, `/places`, `/secteurs`, `/indices`, `/pays` | référentiels | lecteur |
| `/actifs`, `/actifs/{ticker}`, `/actifs/{ticker}/cours` | univers d'actifs, cours consolidés | lecteur |
| `/indicateurs`, `/indicateurs/{code}/observations` | macroéconomie et énergie | lecteur |
| `/sentiment`, `/dataset` | ton GDELT par pays ; table finale du modèle | lecteur |
| `/signaux`, `/trades` | signaux et trades simulés (bloc 2) | lecteur |
| `/chargements`, `/controles/ecarts-sources` | journal des chargements, écarts entre sources | admin |

Chaque route, avec ses paramètres, ses réponses et ses codes d'erreur, est décrite dans la documentation interactive `/docs` servie par l'API et dans `docs/openapi.json` (OpenAPI 3.1) ; `docs/api.md` décrit routes, authentification, autorisation et création des clés. [C5.1] [C5.2] [C5.3]

L'accès exige une clé d'API dans un en-tête : 401 sans clé, 403 avec une clé de lecteur sur une route d'administration. Seules la route de santé et la documentation sont publiques : elles n'exposent aucune donnée. Le serveur ne garde que l'empreinte des clés. La clé d'API est préférée à JWT et OAuth2, faits pour des utilisateurs humains ou des services tiers. [C5.2] [C5.4] OWASP API Top 10 : autorisation par profil, pagination bornée, limitation de débit, requêtes paramétrées, erreurs sans détail technique, en-têtes de sécurité, CORS fermé. [C5.4]

## 7. Exigences transverses

**Versionnement** : code et documentation dans Git ; secrets, données et journaux exclus. [C1.6] [C3.2] **Éco-conception** : requêtes BigQuery minimales, pagination. [C2.3] **Accessibilité** : Markdown structuré, schémas avec texte alternatif et version SVG. [C4.1]
