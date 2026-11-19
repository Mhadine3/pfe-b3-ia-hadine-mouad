# Modèle de données (Merise) et choix du SGBD

Compétence C4, critères 1 (modélisation Merise) et 3 (choix de la base). Démarche du cours, dans l'ordre : **règles de gestion → MCD → MLD → MPD**. Le schéma se déduit des phrases, pas l'inverse.

| Niveau | Document |
|---|---|
| Règles de gestion, dictionnaire | ce fichier, sections 1 et 2 |
| MCD (conceptuel) | section 3, [`mcd.svg`](mcd.svg) / [`mcd.png`](mcd.png) |
| MLD (logique) | section 4, [`mld.svg`](mld.svg) / [`mld.png`](mld.png) |
| MPD (physique, PostgreSQL) | [`../db/schema.sql`](../db/schema.sql) |

Les deux diagrammes sont produits par [`db/generer_diagrammes.py`](../db/generer_diagrammes.py) : le MCD y est décrit en Python, le MLD en est **déduit automatiquement** par les règles de passage, puis comparé au MPD (une table ou une colonne manquante d'un côté ou de l'autre est signalée).

```bash
python db/generer_diagrammes.py     # nécessite Graphviz (commande dot)
```

---

## 1. Règles de gestion

Le métier : chaque jour, le média publie un signal achat/vente explicable par actif, calculé à partir des prix, de la macroéconomie et du sentiment de l'actualité.

**Univers d'actifs**

- **RG1** Un actif est rattaché à **un seul marché de modélisation** (US, EU = France et zone euro, ENERGIE) ; un marché regroupe zéro, un ou plusieurs actifs. Règle d'affectation : un actif du secteur Énergie, ou un ETF énergie, va dans ENERGIE quelle que soit sa place ; sinon, une place US donne US et une place de la zone euro donne EU. C'est ce rattachement qui décide quel modèle XGBoost traite l'actif.
- **RG2** Un actif est coté sur **une seule place de cotation** ; une place cote zéro, un ou plusieurs actifs. La place est identifiée par le suffixe EODHD (US, PA, XETRA, MI, MC, AS, BR).
- **RG3** Une place de cotation est située dans **un seul pays** ; un pays a zéro, une ou plusieurs places. Un pays est identifié par son code ISO 3166-1 et porte aussi son code FIPS, celui qu'utilise GDELT (l'Allemagne est DE en ISO, GM en FIPS).
- **RG4** Un actif est identifié dans les échanges par son **ticker** au format EODHD, `symbole.place` (ex. `TTE.PA`) ; deux actifs ne peuvent pas avoir le même couple (symbole, place).
- **RG5** Un actif est classé dans **zéro ou un secteur** de la nomenclature GICS (un ETF n'a pas de secteur) ; un secteur classe zéro, un ou plusieurs actifs. Les libellés de secteur des pages CAC 40 et Euro Stoxx 50 sont ramenés aux 11 secteurs GICS.
- **RG6** Un actif est soit une action, soit un ETF.
- **RG7** Un actif appartient à **zéro, un ou plusieurs indices** (S&P 500, CAC 40, Euro Stoxx 50) ; un indice contient **au moins un** actif. L'appartenance a une période : date de début, date de fin (vide tant qu'elle dure).
- **RG8** Un actif n'a qu'**une appartenance en cours** à un même indice. Quand il disparaît de la composition scrapée, l'appartenance est close (date de fin) et non supprimée : on garde l'historique, ce qui évite le biais du survivant dans l'entraînement.

**Sources et faits quotidiens**

- **RG9** Les données proviennent de **cinq sources** de natures différentes (REST, fichier, scraping, base de données, big data).
- **RG10** Un cours quotidien concerne **un seul actif**, **un seul jour**, et provient d'**une seule source** ; un actif a au plus un cours par jour **et par source**.
- **RG11** Quand deux sources donnent le cours d'un même actif le même jour (EODHD et DoltHub pour les actions US), la source de **priorité 1** l'emporte dans le cours consolidé : EODHD (priorité 1) fournit la clôture ajustée et couvre l'Europe ; DoltHub (priorité 2) fournit le long historique US, antérieur à ce que donne l'offre gratuite d'EODHD.
- **RG12** Un cours est cohérent : tous les prix sont strictement positifs, le volume est positif ou nul, le plus haut est supérieur ou égal au plus bas, l'ouverture et la clôture sont comprises entre les deux.
- **RG13** Un indicateur (VIX, WTI, Brent, gaz Henry Hub, taux de la Fed, inflation zone euro) est fourni par **une seule source**, a une unité, une fréquence (quotidienne ou mensuelle) et un périmètre (US, zone euro, monde) ; une source fournit zéro, un ou plusieurs indicateurs.
- **RG14** Une observation mesure **un seul indicateur** à une date ; un indicateur a au plus une valeur par date. Une valeur manquante dans le fichier (« . » chez FRED) n'est pas une observation. Une valeur peut être négative (le WTI a coté −37 $ le 20 avril 2020).
- **RG15** Une observation n'est utilisable qu'à partir de sa **date de disponibilité** : date observée + délai de publication pour une série quotidienne (1 jour pour FRED), dernier jour du mois + délai pour une série mensuelle (20 jours pour l'inflation BCE). Le modèle ne doit jamais voir une donnée qui n'était pas encore publiée (pas de fuite d'information).
- **RG16** Un sentiment quotidien décrit **un seul pays** pour **un seul jour** (nombre d'événements, de mentions, ton moyen, score Goldstein moyen) ; un pays a au plus un sentiment par jour. Le sentiment associé à un actif est celui du **pays de sa place de cotation**, pour le **dernier jour complet avant** le jour du cours.

**Journal des chargements**

- **RG17** Une exécution de chargement rejette **zéro, une ou plusieurs lignes par motif** ; un motif (doublon, date invalide, valeur hors domaine…) peut concerner zéro, une ou plusieurs exécutions. Le nombre de lignes rejetées est une propriété du couple (exécution, motif).
- **RG18** Une exécution de chargement concerne **zéro ou une source** (l'étape de calcul du jeu final n'en lit aucune) et enregistre : étape, fichier brut lu, début, fin, statut, lignes lues, écrites, déjà présentes.

**Bloc 2 : modèles, signaux, trades simulés**

- **RG19** Un modèle est spécialisé sur **zéro ou un marché** : un modèle par marché, et un modèle global qui n'en a aucun.
- **RG20** Un signal est émis par **un seul modèle**, pour **un seul actif** et un jour ; un modèle émet au plus un signal par actif et par jour. Tout signal porte son **explication** (contribution de chaque variable) et un résumé lisible pour le média.
- **RG21** Un trade simulé est déclenché par **un seul signal** ; un signal déclenche **au plus un** trade. Les trades sont simulés (paper trading), jamais réels.

---

## 2. Dictionnaire des données

Types logiques ; les types physiques PostgreSQL sont dans `db/schema.sql`. « Id » = identifiant, « Calc » = valeur calculée.

| Entité | Propriété | Type | Description, règle |
|---|---|---|---|
| MARCHE | code_marche (Id) | texte 10 | US, EU, ENERGIE |
| | libelle, description | texte | |
| PAYS | code_pays (Id) | texte 2 | ISO 3166-1 (FR, DE, US…) |
| | code_fips | texte 2 | code GDELT, unique (GM = Allemagne) |
| | nom | texte 60 | |
| | zone_euro | booléen | |
| PLACE_COTATION | code_place (Id) | texte 10 | suffixe EODHD : US, PA, XETRA, MI, MC, AS, BR |
| | nom, devise, fuseau_horaire | texte | devise ISO 4217 (USD, EUR) |
| SECTEUR | code_secteur (Id) | entier | code GICS à deux chiffres (10 = Énergie) |
| | libelle_gics, libelle_fr | texte 60 | |
| INDICE | code_indice (Id) | texte 10 | SP500, CAC40, SX5E |
| | nom, url_wikipedia | texte | page scrapée |
| SOURCE_DONNEES | code_source (Id) | texte 10 | eodhd, fred, bce, wikipedia, dolthub, gdelt (noms des dossiers data/raw) |
| | nom, url, licence | texte | |
| | nature | texte | REST, FICHIER, SCRAPING, BASE_DE_DONNEES, BIG_DATA |
| | priorite_cours | entier | 1 = prioritaire (RG11), vide si pas de cours |
| MOTIF_REJET | code_motif (Id) | texte 30 | DOUBLON, LIGNE_CORROMPUE, DATE_INVALIDE, VALEUR_MANQUANTE, HORS_DOMAINE, INCOHERENCE_OHLC, ACTIF_INCONNU, HORS_PERIMETRE |
| | libelle | texte | |
| ACTIF | id_actif (Id) | entier | numéro attribué par la base |
| | symbole | texte 20 | majuscules (AAPL, TTE, BRK-B) |
| | ticker (Calc) | texte 32 | symbole + "." + place (RG4) |
| | nom | texte 120 | entreprise ou ETF |
| | type_actif | texte | ACTION ou ETF |
| COURS_QUOTIDIEN | id_cours (Id) | entier | |
| | jour | date | ISO 8601, jour de cotation |
| | ouverture, plus_haut, plus_bas, cloture | décimal (18,6) | devise de la place, > 0 (RG12) |
| | cloture_ajustee | décimal (18,6) | dividendes et divisions intégrés ; EODHD seulement |
| | volume | entier long | ≥ 0 |
| INDICATEUR | code_indicateur (Id) | texte 20 | VIX, WTI, BRENT, HENRY_HUB, TAUX_FED, HICP_ZE |
| | libelle, unite | texte | points, USD/baril, USD/MMBtu, % |
| | frequence | texte 1 | J (jour) ou M (mois) |
| | perimetre | texte | US, ZONE_EURO, MONDE |
| | code_serie | texte | identifiant chez la source (VIXCLS, ICP.M.U2.N.000000.4.ANR) |
| | delai_publication_jours | entier | RG15 |
| OBSERVATION_INDICATEUR | id_observation (Id) | entier | |
| | date_observation | date | mensuel : 1er jour du mois |
| | valeur | décimal (14,4) | peut être négative |
| | date_disponibilite (Calc) | date | RG15, calculée par la base si absente |
| SENTIMENT_QUOTIDIEN | id_sentiment (Id) | entier | |
| | jour | date | à partir du 18/02/2015 (début de GDELT 2.0) |
| | nb_evenements, nb_mentions | entier | ≥ 0 |
| | ton_moyen | décimal | [−100 ; 100] |
| | goldstein_moyen | décimal | [−10 ; 10] |
| EXECUTION_CHARGEMENT | id_execution (Id) | entier | |
| | etape | texte | univers, macro, dolthub, eodhd, gdelt, dataset |
| | fichier_brut | texte | chemin relatif dans data/raw |
| | debut, fin | horodatage | avec fuseau |
| | statut | texte | EN_COURS, SUCCES, ECHEC |
| | lignes_lues, lignes_ecrites, lignes_deja_presentes | entier | ≥ 0 ; « déjà présentes » = ignorées à la relance (idempotence) |
| | message | texte | erreur éventuelle |
| *REJETER* (association) | nb_lignes | entier | > 0, lignes rejetées pour ce motif |
| *APPARTENIR* (association) | date_debut, date_fin | date | période d'appartenance à l'indice |
| MODELE | id_modele (Id) | entier | |
| | nom, version, algorithme | texte | (nom, version) unique ; XGBoost par défaut |
| | date_entrainement | horodatage | |
| | debut_apprentissage, fin_apprentissage | date | période d'entraînement |
| | hyperparametres, metriques | JSON | métriques du walk-forward |
| SIGNAL | id_signal (Id) | entier | |
| | jour | date | |
| | decision | texte | ACHAT, VENTE, NEUTRE |
| | probabilite_hausse | décimal | [0 ; 1] |
| | explication | JSON | contribution par variable (ex. valeurs SHAP) |
| | resume_explication | texte | phrase pour le média |
| | cree_le | horodatage | |
| TRADE_SIMULE | id_trade (Id) | entier | |
| | sens | texte | LONG ou SHORT |
| | date_entree, prix_entree, quantite | date, décimal | prix et quantité > 0 |
| | date_sortie, prix_sortie | date, décimal | vides tant que le trade est ouvert |
| | frais | décimal | ≥ 0 |
| | rendement (Calc) | décimal | selon le sens, vide si ouvert |

---

## 3. MCD

16 entités, 16 associations. Identifiants soulignés, associations nommées par un verbe, cardinalités écrites côté entité. **Aucune clé étrangère** : les liens ne sont portés que par les associations.

![MCD Merise du projet : 16 entités (MARCHE, PAYS, PLACE_COTATION, SECTEUR, INDICE, SOURCE_DONNEES, MOTIF_REJET, ACTIF, COURS_QUOTIDIEN, INDICATEUR, OBSERVATION_INDICATEUR, SENTIMENT_QUOTIDIEN, EXECUTION_CHARGEMENT, MODELE, SIGNAL, TRADE_SIMULE) reliées par 16 associations nommées par un verbe, avec leurs cardinalités. ACTIF est au centre : rattaché à un marché, coté sur une place située dans un pays, classé dans un secteur, membre d'indices (APPARTENIR, n,n, datée). Les cours, observations et sentiments sont rattachés à leur actif, indicateur ou pays et à leur source. Le tableau qui suit donne chaque association en texte.](mcd.png)

Version vectorielle, agrandissable sans perte : [`mcd.svg`](mcd.svg).

| Association | Patte 1 | Patte 2 | Règle | Propriétés |
|---|---|---|---|---|
| RATTACHER | ACTIF 1,1 | MARCHE 0,n | RG1 | |
| COTER | ACTIF 1,1 | PLACE_COTATION 0,n | RG2 | |
| SITUER | PLACE_COTATION 1,1 | PAYS 0,n | RG3 | |
| CLASSER | ACTIF 0,1 | SECTEUR 0,n | RG5 | |
| APPARTENIR | ACTIF 0,n | INDICE 1,n | RG7, RG8 | date_debut, date_fin |
| CONCERNER | COURS_QUOTIDIEN 1,1 | ACTIF 0,n | RG10 | |
| PROVENIR | COURS_QUOTIDIEN 1,1 | SOURCE_DONNEES 0,n | RG10, RG11 | |
| FOURNIR | INDICATEUR 1,1 | SOURCE_DONNEES 0,n | RG13 | |
| MESURER | OBSERVATION_INDICATEUR 1,1 | INDICATEUR 0,n | RG14 | |
| DÉCRIRE | SENTIMENT_QUOTIDIEN 1,1 | PAYS 0,n | RG16 | |
| TRACER | EXECUTION_CHARGEMENT 0,1 | SOURCE_DONNEES 0,n | RG18 | |
| REJETER | EXECUTION_CHARGEMENT 0,n | MOTIF_REJET 0,n | RG17 | nb_lignes |
| SPÉCIALISER | MODELE 0,1 | MARCHE 0,n | RG19 | |
| ÉMETTRE | SIGNAL 1,1 | MODELE 0,n | RG20 | |
| VISER | SIGNAL 1,1 | ACTIF 0,n | RG20 | |
| DÉCLENCHER | TRADE_SIMULE 1,1 | SIGNAL 0,1 | RG21 | |

Lecture d'une cardinalité, depuis l'entité où elle est écrite : « un actif est rattaché au minimum 1 fois et au maximum 1 fois à un marché » (1,1) ; « un marché regroupe de 0 à n actifs » (0,n).

**Deux choix à défendre à l'oral**

- *Les sources ne sont pas fusionnées dans le MCD.* COURS_QUOTIDIEN garde la source d'origine (PROVENIR) : un même jour peut exister deux fois pour un actif US, une fois par source. On garde ainsi la trace de la provenance et on peut mesurer l'écart entre EODHD et DoltHub (vue `ecart_sources_cours`). La consolidation (RG11) se fait dans une vue, pas en supprimant des données.
- *APPARTENIR est historisée.* En Merise strict, une association datée se modélise avec une entité DATE (association ternaire). On la simplifie en ajoutant `date_debut` à la clé de la table d'association : c'est l'écart assumé, et la contrainte RG8 (une seule appartenance en cours) est garantie par un index unique partiel.

---

## 4. Passage MCD → MLD

Règles du cours, appliquées par `generer_diagrammes.py` :

| Dans le MCD | Devient dans le MLD | Ici |
|---|---|---|
| Une entité | une table, l'identifiant en clé primaire | 16 tables |
| Une association avec une patte x,1 | une clé étrangère dans la table du côté x,1 | 14 associations → 14 clés étrangères ; patte 0,1 → clé étrangère pouvant être vide (`actif.code_secteur`, `execution_chargement.code_source`, `modele.code_marche`) ; 1,1 face à 0,1 → clé étrangère **unique** (`trade_simule.id_signal`) |
| Une association x,n – x,n | une table d'association, clé composée | APPARTENIR → `composition_indice` (code_indice, id_actif, date_debut) ; REJETER → `rejet_chargement` (id_execution, code_motif) |
| Une propriété d'association | une colonne de la table d'association | date_debut, date_fin ; nb_lignes |

Résultat : **18 tables, 18 clés étrangères** (14 + 2 × 2).

![MLD du projet : 18 tables et 18 clés étrangères, chaque flèche va d'une clé étrangère vers la table référencée. Les associations n,n APPARTENIR et REJETER deviennent les tables composition_indice et rejet_chargement. La liste textuelle complète des tables, clés primaires et clés étrangères suit l'image.](mld.png)

Version vectorielle : [`mld.svg`](mld.svg).

MLD textuel (clé primaire soulignée, `#` = clé étrangère) :

- marche (<u>code_marche</u>, libelle, description)
- pays (<u>code_pays</u>, code_fips, nom, zone_euro)
- place_cotation (<u>code_place</u>, nom, devise, fuseau_horaire, #code_pays)
- secteur (<u>code_secteur</u>, libelle_gics, libelle_fr)
- indice (<u>code_indice</u>, nom, url_wikipedia)
- source_donnees (<u>code_source</u>, nom, nature, url, licence, priorite_cours)
- motif_rejet (<u>code_motif</u>, libelle)
- actif (<u>id_actif</u>, symbole, ticker, nom, type_actif, #code_marche, #code_place, #code_secteur)
- composition_indice (<u>#code_indice, #id_actif, date_debut</u>, date_fin)
- cours_quotidien (<u>id_cours</u>, jour, ouverture, plus_haut, plus_bas, cloture, cloture_ajustee, volume, #id_actif, #code_source)
- indicateur (<u>code_indicateur</u>, libelle, unite, frequence, perimetre, code_serie, delai_publication_jours, #code_source)
- observation_indicateur (<u>id_observation</u>, date_observation, valeur, date_disponibilite, #code_indicateur)
- sentiment_quotidien (<u>id_sentiment</u>, jour, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen, #code_pays)
- execution_chargement (<u>id_execution</u>, etape, fichier_brut, debut, fin, statut, lignes_lues, lignes_ecrites, lignes_deja_presentes, message, #code_source)
- rejet_chargement (<u>#id_execution, #code_motif</u>, nb_lignes)
- modele (<u>id_modele</u>, nom, version, algorithme, date_entrainement, debut_apprentissage, fin_apprentissage, hyperparametres, metriques, #code_marche)
- signal (<u>id_signal</u>, jour, decision, probabilite_hausse, explication, resume_explication, cree_le, #id_modele, #id_actif)
- trade_simule (<u>id_trade</u>, sens, date_entree, prix_entree, quantite, date_sortie, prix_sortie, frais, rendement, #id_signal)

---

## 5. MPD : `db/schema.sql`

Le MPD traduit le MLD pour PostgreSQL :

- **Types précis** : `NUMERIC(18,6)` pour les prix (valeurs exactes, pas d'arrondi binaire), `BIGINT` pour les volumes, `DATE` pour les jours, `TIMESTAMPTZ` pour les horodatages du journal, `JSONB` pour les explications et hyperparamètres, identifiants `GENERATED BY DEFAULT AS IDENTITY`.
- **Contraintes** : `NOT NULL`, clés primaires et étrangères, `CHECK` de domaine (RG12 : prix > 0, plus haut ≥ plus bas, ouverture et clôture dans la bougie ; volume ≥ 0 ; ton dans [−100 ; 100] ; probabilité dans [0 ; 1] ; listes de valeurs).
- **Unicité = import sans doublon.** Chaque table de faits a une clé naturelle `UNIQUE` : l'import utilise `INSERT … ON CONFLICT (clé) DO NOTHING` (ou `DO UPDATE`), et le relancer n'ajoute aucune ligne.

| Table | Clé naturelle (cible de `ON CONFLICT`) |
|---|---|
| marche, pays, place_cotation, secteur, indice, source_donnees, motif_rejet, indicateur | la clé primaire (code) |
| actif | (symbole, code_place), et ticker |
| composition_indice | (code_indice, id_actif) WHERE date_fin IS NULL (index partiel) ; clé primaire (code_indice, id_actif, date_debut) |
| cours_quotidien | (id_actif, jour, code_source) |
| observation_indicateur | (code_indicateur, date_observation) |
| sentiment_quotidien | (code_pays, jour) |
| rejet_chargement | (id_execution, code_motif) |
| modele | (nom, version) |
| signal | (id_modele, id_actif, jour) |
| trade_simule | id_signal |
| execution_chargement | aucune : chaque exécution est un nouvel événement |

- **Index** sur les colonnes filtrées ou jointes : toutes les clés étrangères, `cours_quotidien(jour)`, `observation_indicateur(code_indicateur, date_disponibilite)` (recherche de la dernière valeur disponible), `signal(id_actif, jour)`, `execution_chargement(debut)`. Les contraintes `UNIQUE` créent elles-mêmes un index.
- **Déclencheur** `tg_observation_disponibilite` : calcule `date_disponibilite` (RG15) si l'import ne la fournit pas, et refuse une observation mensuelle qui ne tombe pas le 1er du mois.
- **Données de référence** insérées avec `ON CONFLICT DO NOTHING` : 3 marchés, 7 pays, 7 places, 11 secteurs GICS, 3 indices, 6 sources, 6 indicateurs, 8 motifs de rejet.
- **Rejouable** : `CREATE … IF NOT EXISTS`, `CREATE OR REPLACE` pour les vues, la fonction et le déclencheur, le tout dans une transaction. Testé : appliqué deux fois de suite sur PostgreSQL 16 sans erreur, puis exécuté depuis Python (psycopg), puis par un utilisateur propriétaire de la base sans droit de créer des rôles.

### Vues

| Vue | Rôle |
|---|---|
| `cours_consolide` | un cours par actif et par jour : la source de plus petite `priorite_cours` l'emporte (RG11) |
| `ecart_sources_cours` | contrôle qualité : écart de clôture en % entre deux sources pour un même actif et un même jour |
| `dataset_quotidien` | **table finale pour le modèle** (vue matérialisée) |

### `dataset_quotidien` : la table finale du modèle

Une ligne par actif et par jour de cotation (index unique `(id_actif, jour)`).

| Colonnes | Contenu |
|---|---|
| id_actif, ticker, jour | identification |
| code_marche, code_place, code_pays, code_secteur, type_actif | segmentation (code_marche choisit le modèle) |
| ouverture, plus_haut, plus_bas, cloture, cloture_ajustee, volume, source_cours | cours consolidé (RG11) |
| vix, petrole_wti, petrole_brent, gaz_henry_hub, taux_fed, inflation_zone_euro | dernière valeur **disponible** au jour J (RG15) ; vide si la dernière valeur a plus de 10 jours (série quotidienne) ou 75 jours (série mensuelle) |
| sentiment_jour, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen | sentiment du pays de la place, dernier jour complet **avant** J, au plus 7 jours d'ancienneté (RG16) ; vide avant 2015 (XGBoost gère les valeurs manquantes) |

C'est une **vue matérialisée** : le calcul (jointures « dernière valeur connue ») est fait une fois après chaque import, puis lu souvent par l'API et par l'entraînement. L'étape `dataset` du chargement la rafraîchit :

```sql
REFRESH MATERIALIZED VIEW CONCURRENTLY dataset_quotidien;  -- l'API continue de lire pendant le calcul
```

Points de vigilance pour le modèle : `cloture` n'est pas ajustée des divisions d'actions (DoltHub ne fournit pas de clôture ajustée) ; les rendements doivent être calculés sur `cloture_ajustee` quand elle existe, ou les jours de division écartés.

### Rôle lecture seule `api_lecture`

Le schéma crée le rôle `api_lecture` (connexion autorisée, **sans mot de passe**), lui donne `SELECT` sur toutes les tables et vues (y compris les futures) et force `default_transaction_read_only = on`. Aucun secret n'est écrit dans le dépôt. Mise en service, une seule fois :

```bash
psql -h localhost -U postgres -d pfe_signaux -c "\password api_lecture"     # saisie masquée du mot de passe
# puis dans .env (jamais versionné) :
# DATABASE_URL_API=postgresql://api_lecture:<mot_de_passe>@localhost:5432/pfe_signaux
```

Si l'utilisateur qui applique le schéma n'a pas le droit de créer des rôles, le script affiche un avertissement et applique tout le reste.

### Commandes

```bash
createdb -h localhost -U postgres pfe_signaux
psql -h localhost -U postgres -d pfe_signaux -v ON_ERROR_STOP=1 -f db/schema.sql      # rejouable
```

---

## 6. Choix du SGBD : PostgreSQL

**Les questions du cours, et nos réponses**

| Question | Réponse du projet | Conséquence |
|---|---|---|
| Le modèle est-il fortement relationnel ? | Oui : 16 entités, 18 clés étrangères, une association n,n historisée, des jointures systématiques (actif ↔ place ↔ pays ↔ sentiment ; jour ↔ macro) | base relationnelle, intégrité référentielle garantie par le moteur |
| Combien de données ? | ~600 actifs × ~25 ans × 252 jours ≈ 4 M cours au plus, × 2 sources ; quelques dizaines de milliers d'observations macro et de sentiments | volume modeste pour un SGBD relationnel ; pas besoin d'un système distribué (le big data reste dans BigQuery, on n'importe que l'agrégat par pays et par jour) |
| Combien d'accès simultanés ? | un chargement quotidien en écriture, quelques lectures concurrentes (API, entraînement, notebooks) | il faut un serveur multi-utilisateur avec des rôles (écriture pour l'import, lecture seule pour l'API) |
| Où, à quel coût ? | en local (Windows, Linux, macOS) ou chez un hébergeur gratuit (Neon, Supabase, Render proposent PostgreSQL) | logiciel libre, gratuit, installable partout |
| Que sait faire l'entreprise ? | un média qui publie des données : SQL standard, outils de BI et Python (pandas, SQLAlchemy) s'y connectent directement | pas de compétence rare requise |

**Ce que PostgreSQL apporte à ce modèle précisément**

- l'intégrité exigée par les règles de gestion : clés étrangères, `CHECK`, index unique **partiel** (RG8), colonnes **calculées** (ticker, rendement), déclencheur (RG15) ;
- l'import idempotent natif : `INSERT … ON CONFLICT` ;
- les requêtes « dernière valeur connue à la date J » (`LATERAL`, `DISTINCT ON`) et la **vue matérialisée** rafraîchie sans bloquer les lectures ;
- `JSONB` pour les explications des signaux (bloc 2) sans créer une table par variable ;
- les rôles et `default_transaction_read_only` pour une API strictement en lecture.

**Alternatives écartées**

| SGBD | Pourquoi pas ici |
|---|---|
| SQLite | un fichier, sans serveur ni rôles : impossible de donner à l'API un compte en lecture seule distinct de l'import ; écritures concurrentes limitées ; pas de vue matérialisée ni de `REFRESH CONCURRENTLY`. Très bien pour un prototype, pas pour une base partagée par l'import, l'API et l'entraînement. |
| MySQL / MariaDB | relationnel et gratuit, donc défendable ; écarté car il n'a ni index partiel (RG8), ni vue matérialisée, ni `DISTINCT ON`, et ses `CHECK` ne sont appliqués que depuis la version 8.0.16. Il aurait fallu reporter ces règles dans le code Python. |
| MongoDB | orienté documents : pas de jointures ni de clés étrangères garanties par le moteur, alors que le MCD du projet est fait de liens. Les règles de gestion deviendraient du code applicatif. Utile pour des documents hétérogènes, ce que les données du projet ne sont pas. |
| TimescaleDB | extension de PostgreSQL pour séries temporelles (hypertables, compression). Pertinente à partir de centaines de millions de lignes ; à 4 M de lignes, un index `(id_actif, jour)` suffit. Elle reste une évolution possible **sans changer de SGBD** si l'univers grossit (données intrajournalières). |
| BigQuery | déjà utilisé pour GDELT (table très volumineuse). Mais il est facturé à la requête, sans clés étrangères appliquées ni transactions classiques, et demande un compte cloud : mauvais choix pour une base que le jury doit pouvoir réinstaller en local. |

En résumé : **un MCD Merise fortement relationnel, un volume de quelques millions de lignes, une base partagée par trois usages avec des droits différents, une installation gratuite et reproductible** → PostgreSQL.
