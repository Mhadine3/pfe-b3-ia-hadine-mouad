# Modèle de données (Merise)

Base relationnelle PostgreSQL. Le modèle physique exécutable est [`db/schema.sql`](../db/schema.sql).

## Modèle conceptuel (MCD)

### Entités

| Entité | Identifiant | Origine |
|---|---|---|
| ACTIF | actif_id | Wikipedia, plus 2 ETF ajoutés par configuration |
| INDICE | indice_id | référentiel : S&P 500, CAC 40, Euro Stoxx 50 |
| SECTEUR | secteur_id | référentiel : 11 secteurs GICS |
| MARCHÉ | marche_id | référentiel : US, France/zone euro, énergie |
| PAYS | code_fips | référentiel, codes FIPS utilisés par GDELT |
| SOURCE | source_id | référentiel : provenance des données |
| COURS | actif + date + source | DoltHub, EODHD |
| ÉVÉNEMENT_TITRE | actif + date + type | DoltHub : splits et dividendes |
| INDICATEUR | indicateur_id | référentiel : 8 séries macro et énergie |
| OBSERVATION | indicateur + date | FRED, BCE |
| SENTIMENT | pays + date | GDELT, agrégé dans BigQuery |
| MODÈLE, SIGNAL, TRADE_SIMULÉ | identifiants propres | étape suivante du projet |
| EXÉCUTION | execution_id | journal des chargements |

### Associations et cardinalités

| Association | Côté gauche | Côté droit | Traduction |
|---|---|---|---|
| APPARTENIR_À (avec première et dernière observation) | ACTIF (0,n) | INDICE (0,n) | table `composition_indice` |
| CLASSER | ACTIF (0,1) | SECTEUR (0,n) | clé étrangère `actif.secteur_id` |
| RELEVER_DE | ACTIF (1,1) | MARCHÉ (0,n) | clé étrangère `actif.marche_id` |
| ÊTRE_COTÉ_DANS | ACTIF (1,1) | PAYS (0,n) | clé étrangère `actif.code_pays` |
| AVOIR_COURS | COURS (1,1) | ACTIF (0,n) | clé étrangère, entité faible |
| PROVENIR_DE | COURS (1,1) | SOURCE (0,n) | clé étrangère, entité faible |
| SUBIR | ÉVÉNEMENT_TITRE (1,1) | ACTIF (0,n) | clé étrangère, entité faible |
| MESURER | OBSERVATION (1,1) | INDICATEUR (0,n) | clé étrangère, entité faible |
| FOURNIR | INDICATEUR (1,1) | SOURCE (0,n) | clé étrangère `indicateur.source_id` |
| CONCERNER | SENTIMENT (1,1) | PAYS (0,n) | clé étrangère, entité faible |
| VISER | SIGNAL (1,1) | ACTIF (0,n) | clé étrangère `signal.actif_id` |
| PRODUIRE | SIGNAL (1,1) | MODÈLE (0,n) | clé étrangère `signal.modele_id` |
| DÉCLENCHER | TRADE_SIMULÉ (1,1) | SIGNAL (0,1) | clé étrangère unique `trade_simule.signal_id` |
| CIBLER | MODÈLE (0,1) | MARCHÉ (0,n) | clé étrangère `modele.marche_id`, vide pour le modèle global |
| ATTESTER | ÉVÉNEMENT_TITRE (1,1) | SOURCE (0,n) | clé étrangère `evenement_titre.source_id` |
| TRACER | EXÉCUTION (0,1) | SOURCE (0,n) | clé étrangère `execution_chargement.source_id` |

![MCD](mcd.svg)

## Modèle logique (MLD)

![MLD](mld.svg)

Les schémas sont générés depuis la base par `python -m db.generer_diagrammes` (versions PNG pour le dossier : `mcd.png`, `mld.png`).

Clés primaires en **gras**, clés étrangères précédées de `#`.

- source (**source_id**, code, nature, nom, priorite_cours)
- marche (**marche_id**, code, libelle)
- pays (**code_fips**, code_iso, nom, zone_euro)
- secteur (**secteur_id**, libelle)
- indice (**indice_id**, code, nom)
- actif (**actif_id**, ticker, symbole_dolthub, nom, type_actif, bourse, devise, #code_pays, #secteur_id, #marche_id)
- composition_indice (**#indice_id, #actif_id**, premiere_observation, derniere_observation)
- cours_quotidien (**#actif_id, date_cours, #source_id**, ouverture, haut, bas, cloture, cloture_ajustee, volume, volume_ajuste)
- evenement_titre (**#actif_id, date_effet, type_evenement**, valeur, #source_id)
- indicateur (**indicateur_id**, code, libelle, unite, frequence, zone, #source_id, delai_publication_jours)
- observation_indicateur (**#indicateur_id, date_observation**, valeur)
- sentiment_quotidien (**#code_pays, date_sentiment**, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen)
- modele (**modele_id**, nom, version, #marche_id, entraine_le)
- signal (**signal_id**, #actif_id, #modele_id, date_signal, direction, probabilite, explication)
- trade_simule (**trade_id**, #signal_id, date_entree, prix_entree, date_sortie, prix_sortie)
- execution_chargement (**execution_id**, etape, #source_id, debut, fin, statut, nb_lus, nb_rejetes, nb_ecrits, rejets, message)

## Vues

| Vue | Rôle |
|---|---|
| `v_cours_consolide` | une ligne par actif et par jour, celle de la source prioritaire (`source.priorite_cours`) |
| `v_ecart_sources` | contrôle qualité : écart entre DoltHub et EODHD sur un même cours |
| `dataset_quotidien` | vue matérialisée finale : une ligne par actif et par jour, avec cours, macro et sentiment |

## Règles d'agrégation

Le code est dans [`aggregation/regles.py`](../aggregation/regles.py), les tests dans [`tests/test_regles.py`](../tests/test_regles.py).

| Sujet | Problème | Règle |
|---|---|---|
| Tickers | BRK.B chez Wikipedia et DoltHub, BRK-B.US chez EODHD ; .DE chez Wikipedia, .XETRA chez EODHD | Format EODHD comme clé `actif.ticker`, symbole DoltHub conservé à part |
| Doublons d'actifs | Une valeur peut figurer dans le CAC 40 et l'Euro Stoxx 50 | Un seul actif, une ligne de composition par indice |
| Secteurs | Trois nomenclatures selon les pages Wikipedia | Tout est ramené aux 11 secteurs GICS |
| Marché | Le projet prévoit un modèle par marché | Secteur Energy → ENERGIE, sinon pays US → US, sinon FR_EU |
| Prix DoltHub | Non ajustés : AAPL passe de 499,23 à 129,04 au split du 31/08/2020 | `cloture_ajustee` recalculée sur tout l'historique à partir des splits et dividendes |
| Volumes | EODHD livre un volume ajusté des splits, DoltHub un volume brut | `volume` garde la valeur fournie, `volume_ajuste` est comparable entre sources |
| Sources de cours | DoltHub et EODHD peuvent couvrir le même jour | Les deux sont gardées ; `v_cours_consolide` retient DoltHub puis EODHD |
| Cours corrompus | Prix manquant, nul ou négatif, haut < bas, clôture hors de la fourchette, volume négatif, date future | Ligne rejetée et comptée par motif dans `execution_chargement.rejets` |
| Publication macro | Une valeur datée d'un mois n'est connue que plus tard | `delai_publication_jours` : la table finale ne prend que les valeurs déjà publiées |
| Sentiment | La journée en cours n'est pas terminée à la clôture | La table finale prend le sentiment de la veille |
| Données personnelles | GDELT contient des noms d'acteurs et des URL | Seuls des agrégats par pays et par jour entrent dans la base |

Les délais de `delai_publication_jours` (1, 7 ou 50 jours) sont des estimations prudentes, pas des dates de publication exactes.

## Limites connues

- **Dividendes DoltHub avant un split** : la base des montants n'est pas homogène. Pour AAPL en 2020, le dividende de mai vaut 0,82 (avant split) et celui d'août 0,205 (après split). Contrôle sur 170 jours de 2020 contre `adjusted_close` d'EODHD : écart moyen 0,0244 %, écart maximal 0,8121 %, contre 302,50 % sans ajustement. L'erreur reste sous 1 % dans ce cas et ne touche que les cours antérieurs au split.
- **Biais du survivant** : l'univers vient de la composition actuelle des indices. Les valeurs sorties d'un indice avant le premier chargement n'y figurent pas. `composition_indice` garde l'historique à partir du premier chargement seulement.
- **Devises** : les cours restent dans leur devise (`actif.devise`) ; aucune conversion EUR/USD n'est faite.
- **Pays d'un actif** : c'est le pays de cotation, pas celui du siège. Une société cotée à Milan et enregistrée aux Pays-Bas est rattachée à l'Italie.
