# Journal des règles de nettoyage et d'homogénéisation

Compétence C3 (critère 3 : choix de nettoyage et d'homogénéisation des formats). Usage des données : **alimenter un modèle XGBoost de signaux d'achat/vente**, un modèle par marché, validé en walk-forward. Chaque règle est jugée à cette aune : une valeur fausse ou inventée devient une variable du modèle, et donc un signal faux publié par le média.

Pour chaque règle : **RÈGLE** (ce que fait le code), **POURQUOI** (justification au regard de cet usage), **IMPACT** (lignes ou valeurs touchées, avant/après), **OÙ** (fichier et fonction).

## 1. La chaîne et la preuve des impacts

```
data/raw/ ──► 01 BRUT ──► 02 NETTOYÉ ──► 03 HOMOGÈNE ──► 04 AGRÉGÉ ──► 05 FINAL ──► PostgreSQL ──► dataset_quotidien
```

| Étape | Fonction (`aggregation/etapes.py`) | Ce qu'elle fait | Fichier écrit dans `data/etapes/<run_id>/` |
|---|---|---|---|
| 01 brut | `etape_01_brut` | copie le **dernier** fichier brut de chaque source (pour FRED : le dernier de chaque série) et le lit en texte, sans rien interpréter | `01_brut/<source>/<fichier d'origine>` |
| 02 nettoyé | `etape_02_nettoyer` | par source : entrées corrompues, doublons exacts, nombres, valeurs manquantes, valeurs hors domaine, bougies incohérentes | `02_nettoye/<source>.csv` |
| 03 homogène | `etape_03_homogeneiser` | formats communs : noms de colonnes, dates ISO 8601, types et précision, libellés (indices, tickers, secteurs, pays), puis doublons de clé | `03_homogene/<source>.csv` |
| 04 agrégé | `etape_04_agreger` | périmètre (`--depuis`) et liens entre sources : ticker → univers d'actifs, série → indicateur | `04_agrege/<source>.csv` |
| 05 final | `etape_05_finaliser` | une table par cible de la base, avec exactement ses colonnes | `05_final/<table>.csv` |
| import | `aggregation/chargement.py` | écriture idempotente, puis calcul de la table finale du modèle | `05_final/dataset_quotidien.csv` (export de la vue) |

**Les impacts sont produits par le script à chaque exécution**, pas recopiés à la main :

- `data/etapes/<run_id>/impacts.csv` et `impacts.md` : une ligne par règle appliquée et par source (lignes avant, après, rejetées, valeurs modifiées, détail) ;
- `data/etapes/<run_id>/rejets/<source>.csv` : les lignes rejetées elles-mêmes, **dans leur état d'origine**, avec la règle, le motif, le fichier et le numéro de ligne. Une ligne rejetée est **isolée pour analyse**, jamais perdue en silence ;
- dans la base : `rejet_chargement` (lignes rejetées par motif et par exécution) et `execution_chargement` (lignes lues, écrites, déjà présentes) ;
- dans le journal `logs/agregation_<run_id>.log` : chaque règle qui rejette au moins une ligne.

```sql
-- Rejets du dernier chargement EODHD, par motif
SELECT r.code_motif, m.libelle, r.nb_lignes
FROM rejet_chargement r JOIN motif_rejet m USING (code_motif)
WHERE r.id_execution = (SELECT max(id_execution) FROM execution_chargement WHERE code_source = 'eodhd');
```

L'ordre compte : les doublons **de clé** (R16) sont cherchés **après** la normalisation des dates et des tickers, sinon « 12/11/2026 » et « 2026-11-12 », ou « BRK.B » et « BRK-B », passeraient pour deux lignes différentes.

## 2. Les règles

Toutes les fonctions sont dans `aggregation/regles.py`. Ce sont des **fonctions pures** : elles reçoivent un tableau et renvoient le tableau gardé et un `Impact`, sans lire de fichier ni la base ; elles sont testées une par une dans `tests/test_regles.py`. Les valeurs de référence (places, secteurs, pays, séries) sont dans `aggregation/referentiels.py`, vérifiées contre la base par `tests/test_chargement.py`.

Les impacts donnés ici viennent de l'exécution sur les **données de test** `tests/fixtures/raw/` (voir section 4), pas de données réelles : sur une vraie collecte, ils se lisent dans `impacts.md`.

### Entrées corrompues

| | R01 Lignes corrompues | R03 Nombres illisibles |
|---|---|---|
| **RÈGLE** | rejette une ligne qui n'a pas le nombre de champs de l'en-tête (tronquée ou trop longue) ou qui contient un octet non UTF-8 | convertit le texte en nombre ; un texte qui n'est pas un nombre (« abc ») rend la ligne corrompue. La virgule décimale (« 235,60 ») est acceptée |
| **POURQUOI** | une ligne tronquée a ses colonnes décalées : un volume pourrait être lu comme un prix. Impossible de la réparer sans deviner | un prix illisible ne peut pas être corrigé sans l'inventer ; la virgule, elle, n'est qu'une autre écriture du même nombre |
| **IMPACT (test)** | wikipedia 20 → 19 (`CAC 40,BNP.PA` sans nom ni secteur) ; dolthub 20 → 19 (ligne AAPL sans volume) | eodhd 30 → 29 (clôture `abc` de MC.PA) ; 1 virgule convertie (SAP.XETRA) |
| **OÙ** | `supprimer_lignes_corrompues` ; le lecteur `etapes.lire_csv_brut` compte les champs | `convertir_nombres`, `lire_nombre` |
| Motif en base | `LIGNE_CORROMPUE` | `LIGNE_CORROMPUE` |

### Doublons

| | R02 Doublons exacts | R16 Doublons de clé |
|---|---|---|
| **RÈGLE** | rejette une ligne identique, champ pour champ, à une ligne précédente du même fichier | une seule ligne par **clé naturelle**, la première ; clés : `(ticker, jour)` pour un cours, `(code_indicateur, date_observation)`, `(code_pays, jour)`, `(code_indice, ticker)` |
| **POURQUOI** | la même mesure reçue deux fois (reprise d'une requête par paquets) compterait double dans les moyennes et les volumes | ce sont les clés des contraintes `UNIQUE` de la base (RG10, RG14, RG16) : la base refuserait le doublon, et deux cours différents pour le même jour rendent le rendement du jour indéfini |
| **IMPACT (test)** | eodhd 31 → 30, fred 51 → 50, bce 7 → 6, gdelt 20 → 19, wikipedia 19 → 18 | eodhd 24 → 23 : AAPL du `12/11/2026` = AAPL du `2026-11-12` |
| **OÙ** | `supprimer_doublons_exacts` | `supprimer_doublons_cle` |
| Motif en base | `DOUBLON` | `DOUBLON` |

Les deux copies d'un même cours venant de **deux sources** (EODHD et DoltHub) ne sont pas des doublons : elles sont gardées toutes les deux (provenance, contrôle `ecart_sources_cours`) et la vue `cours_consolide` retient la source prioritaire (RG11).

### Valeurs manquantes : supprimer, compléter ou marquer

| | R04 Valeurs manquantes |
|---|---|
| **RÈGLE** | « vide », `.` (FRED), `N/A`, `nan` (case vide de Wikipedia), `null` sont des valeurs manquantes. Valeur **obligatoire** manquante : la ligne est **supprimée**. Valeur **facultative** manquante : la ligne est gardée, la case est **marquée vide** (NULL en base). Aucune valeur n'est **complétée** |
| **POURQUOI** | compléter un prix ou un indicateur reviendrait à inventer une variable du modèle. Une case vide, en revanche, est gérée nativement par XGBoost. La « dernière valeur connue » d'un indicateur n'est pas recopiée dans les fichiers : la vue `dataset_quotidien` la cherche au moment du calcul, avec une ancienneté maximale (10 jours, 75 pour une série mensuelle) et sans fuite d'information (RG15) |
| **IMPACT (test)** | fred 50 → 47 (3 `.` ou vides) ; bce 6 → 5 (inflation d'octobre pas encore publiée) ; eodhd 29 → 28 (volume `N/A`) ; wikipedia 18 → 17 (ticker `nan`). Marquées : 1 clôture ajustée (eodhd), 1 ton (gdelt) |
| **OÙ** | `traiter_valeurs_manquantes`, `est_manquant` |
| Motif en base | `VALEUR_MANQUANTE` |

| Source | Obligatoires (ligne supprimée) | Facultatives (marquées vides) |
|---|---|---|
| EODHD | date, ticker, open, high, low, close, volume | adjusted_close |
| DoltHub | date, act_symbol, open, high, low, close, volume | (clôture ajustée absente de la source : toujours vide) |
| FRED, BCE | date, valeur | aucune |
| Wikipedia | indice, ticker, entreprise | secteur (un ETF n'en a pas) |
| GDELT | jour, pays, nb_evenements, nb_mentions | ton_moyen, goldstein_moyen |

Le volume n'est pas complété par 0 : un volume nul signifie « aucun échange », pas « inconnu ».

### Valeurs hors domaine et incohérences

| | R05 Hors domaine | R06 Bougie incohérente |
|---|---|---|
| **RÈGLE** | rejette une valeur hors de son domaine : prix > 0, volume ≥ 0, ton dans [−100 ; 100], Goldstein dans [−10 ; 10], comptages ≥ 0, jour de cours entre 1990-01-01 et aujourd'hui, jour GDELT à partir du 2015-02-18 | rejette un cours où plus haut < plus bas, ou dont l'ouverture ou la clôture sort de [plus bas ; plus haut] |
| **POURQUOI** | ce sont des valeurs impossibles : un prix négatif ou nul ferait exploser le calcul du rendement (division, logarithme). Les bornes sont celles des `CHECK` de `db/schema.sql` (RG12) : filtrer **avant** l'insertion permet de compter et d'isoler, au lieu de faire échouer tout l'import. Les indicateurs n'ont **pas** de borne : le WTI a coté −37 $ le 20 avril 2020 (RG14) | une bougie impossible signale une erreur de saisie ou de colonne ; elle fausserait les variables de volatilité (amplitude haut − bas) |
| **IMPACT (test)** | eodhd 28 → 27 (clôture −120,1) ; dolthub 19 → 17 (plus bas à 0, volume −5) ; gdelt 19 → 18 (ton 150) | eodhd 27 → 26 (clôture 122,9 > plus haut 121,5) ; dolthub 17 → 16 (plus bas > plus haut) |
| **OÙ** | `rejeter_hors_domaine`, `Domaine` ; bornes dans `referentiels.py` | `rejeter_bougies_incoherentes` |
| Motif en base | `HORS_DOMAINE` | `INCOHERENCE_OHLC` |

### Dates : un seul format, ISO 8601

| | R08 Dates |
|---|---|
| **RÈGLE** | toutes les dates deviennent des dates ISO 8601 (`AAAA-MM-JJ`, type `DATE` en base). Formats lus : `2026-11-12`, `2026-11-12 00:00:00` (DoltHub), `20261112` (GDELT), `12/11/2026`. Une date à barres est lue **jour/mois/année** (usage français), jamais mois/jour. Une date mensuelle (BCE `2026-09`) est ramenée au **1er du mois**. Date illisible ou impossible (`2026-13-45`) : rejet |
| **POURQUOI** | le jour est la clé qui relie prix, macroéconomie et sentiment : une date mal lue décale une variable d'un jour, et le modèle verrait l'avenir (fuite d'information). Le 1er du mois est la convention du MPD pour les séries mensuelles (le déclencheur de la base refuse une autre date) |
| **IMPACT (test)** | eodhd 26 → 25 (`2026-13-45`), 1 date réécrite (`12/11/2026`) ; dolthub 1 réécrite (avec heure) ; gdelt 1 réécrite (`20261111`) ; bce 5 réécrites (mois → 1er du mois) |
| **OÙ** | `normaliser_dates`, `lire_date` |
| Motif en base | `DATE_INVALIDE` |

### Unités et types : une unité et un type par colonne

| | R07 Noms de colonnes | R09 Types et précision | R10 Textes |
|---|---|---|---|
| **RÈGLE** | noms communs à toutes les sources, ceux de la base (`open` → `ouverture`, `TIME_PERIOD` → `date_observation`…) | volumes et comptages en **entiers** ; prix arrondis à **6 décimales**, valeurs d'indicateurs à 4, ton à 4, Goldstein à 3 (précision des colonnes `NUMERIC`) | espaces superflus retirés, nom limité à 120 caractères |
| **POURQUOI** | EODHD et DoltHub décrivent la même chose avec les mêmes noms anglais, FRED nomme sa colonne de date `observation_date` ou `DATE` selon la version : un seul vocabulaire évite les jointures fausses | la base arrondirait d'elle-même ; le faire avant permet de contrôler la cohérence (R06) sur les valeurs réellement stockées et de comparer à l'identique à la relance (idempotence) |  « LVMH   Moët » et « LVMH Moët » sont le même nom |
| **IMPACT (test)** | renommages listés dans `impacts.md` | gdelt : 13 valeurs arrondies (Goldstein à 3 décimales) | wikipedia : 1 nom nettoyé |
| **OÙ** | `renommer_colonnes` | `convertir_types` | `nettoyer_textes` |

**Unités conservées, documentées, pas converties.** Les prix restent dans la **devise de leur place** (`place_cotation.devise` : USD ou EUR) : chaque modèle est entraîné par marché sur des rendements, sans mélanger les devises, donc aucune conversion de change n'est nécessaire. Unités des indicateurs : `indicateur.unite` (points, USD/baril, USD/MMBtu, %). Volume : nombre de titres échangés.

### Libellés : un référentiel de valeurs

| | R11 Indices | R12 Tickers | R13 Secteurs | R14 Pays | R15 Indicateurs |
|---|---|---|---|---|---|
| **RÈGLE** | « S&P 500 », « cac 40 », « Euro Stoxx 50 » → `SP500`, `CAC40`, `SX5E` ; autre indice : rejet | ticker au format de la base `SYMBOLE.PLACE` (voir ci-dessous) ; place hors périmètre : rejet | libellé → code GICS à deux chiffres, après normalisation (casse, accents, `&`) ; libellés ICB des pages européennes ramenés au GICS ; inconnu : **marqué vide**, pas rejeté | code FIPS de GDELT → ISO 3166-1 : `GM` → `DE`, `SP` → `ES`, casse ignorée ; pays hors périmètre : rejet | identifiant de série → code de la base : `VIXCLS` → `VIX`, `hicp` → `HICP_ZE` |
| **POURQUOI** | le code d'indice est la clé de `composition_indice` | le ticker est la **clé commune** qui relie Wikipedia, EODHD et DoltHub au même actif | « Energy », « ENERGY » et « Oil & Gas » doivent donner le même secteur : c'est lui qui envoie un actif dans le modèle ENERGIE (RG1). Un secteur inconnu ne doit pas faire perdre les cours d'un actif | la base identifie les pays en ISO ; sans conversion, le sentiment de l'Allemagne (`GM`) ne serait jamais relié aux actions de Xetra (`DE`) | une série inconnue n'a ni unité ni délai de publication (RG15) |
| **IMPACT (test)** | wikipedia 17 → 16 (`Dow Jones`) | wikipedia 16 → 15 (`NOKIA.HE`), 8 réécrits ; eodhd 25 → 24 (`VOW3.F`), 2 réécrits (`tte.pa`, `xle.us`) | 14 reconnus (dont `information technology`, `FINANCIALS`, `Oil & Gas`), 1 marqué vide (`Semi-conducteurs`) | gdelt 18 → 17 (`UK`) ; 5 codes convertis (`GM`, `gm`, `SP`) | aucune série inconnue |
| **OÙ** | `harmoniser_indices` | `harmoniser_tickers`, `decouper_ticker`, `normaliser_symbole` | `harmoniser_secteurs`, `normaliser_libelle` | `convertir_pays_fips` | `relier_indicateurs` |
| Motif en base | `HORS_PERIMETRE` | `HORS_PERIMETRE` | aucun (valeur marquée) | `HORS_PERIMETRE` | `HORS_PERIMETRE` |

**Règle d'harmonisation des tickers** (R12), commune aux trois sources :

| Source | Écriture d'origine | Règle | Résultat |
|---|---|---|---|
| EODHD | `SYMBOLE.PLACE`, suffixe EODHD (`AAPL.US`, `BRK-B.US`, `SAP.XETRA`) | majuscules ; le suffixe doit être une place du référentiel | inchangé (`tte.pa` → `TTE.PA`) |
| DoltHub | symbole US sans suffixe, point interne (`BRK.B`) | point interne → tiret, place `US` | `BRK-B.US` |
| Wikipedia S&P 500 | symbole sans suffixe (`BRK.B`) | idem DoltHub : le point **n'est pas** un suffixe | `BRK-B.US` |
| Wikipedia CAC 40, Euro Stoxx 50 | suffixe Yahoo (`TTE.PA`, `SAP.DE`, `MT.AS`) ou aucun | suffixe Yahoo → suffixe EODHD (`.DE` → `.XETRA`) ; sans suffixe : place de l'indice (CAC 40 → `PA`) ; `.HE`, `.IR`… → hors périmètre | `SAP.XETRA` |

Le symbole retenu est celui d'EODHD (`BRK-B`), car `ticker` est en base la concaténation `symbole || '.' || code_place` (RG4) et doit pouvoir être envoyé tel quel à l'API EODHD.

### Périmètre et liens entre sources (04 agrégé)

| | R17 Période | R18 Actif inconnu | R19 ETF suivis | R20 Fusion multi-indices | R21 Marché |
|---|---|---|---|---|---|
| **RÈGLE** | ne garde que les dates ≥ `--depuis` (2021-01-01 par défaut) | un cours n'est gardé que si son ticker est dans l'univers d'actifs (base ou fichier Wikipedia de l'exécution) | ajoute à l'univers les ETF suivis absents des indices (XLE) | un actif présent dans plusieurs indices ne donne qu'une ligne ; nom et secteur pris dans l'indice le plus fiable : S&P 500, puis CAC 40 (GICS), puis Euro Stoxx 50 (ICB) | marché de modélisation : secteur Énergie ou ETF énergie → `ENERGIE` ; sinon place US → `US`, zone euro → `EU` (RG1) |
| **POURQUOI** | même fenêtre pour toutes les sources ; ce n'est pas un rejet (pas de motif) : les lignes plus anciennes ne sont pas fausses | un cours sans actif n'a ni marché ni secteur : aucun modèle ne peut l'utiliser (et la clé étrangère le refuserait) | sans cela l'ETF énergie, collecté par EODHD, serait rejeté comme inconnu | TotalEnergies (CAC 40 et Euro Stoxx 50) doit rester **un** actif, avec ses **deux** appartenances | c'est ce rattachement qui choisit le modèle XGBoost |
| **IMPACT (test)** | eodhd 23 → 22 (cours de 2020) ; fred 47 → 45 | eodhd 22 → 21 (`ZZZZ.US`) ; dolthub 16 → 15 (`QQQQ.US`) | 14 → 15 actifs (`XLE.US`) | 15 → 14 (TTE.PA) | ENERGIE 4, EU 6, US 5 |
| **OÙ** | `filtrer_periode` | `relier_actifs` | `ajouter_etf_suivis`, `referentiels.ETF_SUIVIS` | `fusionner_actifs` | `affecter_marches` |
| Motif en base | aucun | `ACTIF_INCONNU` | aucun | aucun | aucun |

## 3. À l'import : ce que décide la base

L'import est **idempotent** (relancé deux fois, aucune ligne en double) : voir `IMPORT.md`. Les clés naturelles des contraintes `UNIQUE` (les mêmes que R16) décident de ce qui existe déjà :

| Table | Clé | Conflit | Pourquoi |
|---|---|---|---|
| `actif` | (symbole, code_place) | `DO UPDATE` si nom, secteur, marché ou type a changé | Wikipedia corrige un nom ou un secteur : la dernière version fait foi |
| `composition_indice` | appartenance en cours (index partiel) | `DO NOTHING` ; une appartenance absente du dernier scraping est **close** (`date_fin`), pas supprimée | la date de début ne doit pas bouger à chaque relance ; l'historique évite le biais du survivant (RG8) |
| `cours_quotidien` | (id_actif, jour, code_source) | `DO UPDATE` si une valeur diffère | EODHD recalcule la clôture ajustée après chaque dividende |
| `observation_indicateur` | (code_indicateur, date_observation) | `DO UPDATE` si la valeur diffère | FRED et la BCE révisent leurs séries (inflation provisoire puis définitive) |
| `sentiment_quotidien` | (code_pays, jour) | `DO UPDATE` si une valeur diffère | GDELT complète le dernier jour au fil des mises à jour |

Une ligne identique n'est jamais réécrite : elle est comptée dans `lignes_deja_presentes`. Un ticker du fichier final absent de la table `actif` est compté en `ACTIF_INCONNU`.

## 4. Exemple d'exécution sur les données de test

**Ces chiffres viennent des données de test** `tests/fixtures/raw/`, de petits fichiers au format exact des fichiers bruts, construits pour contenir volontairement chaque défaut : doublons exacts, date `12/11/2026` doublon d'une date ISO, ligne tronquée, `.` de FRED, valeurs `N/A` et `nan`, texte dans une colonne de prix, virgule décimale, prix négatif et nul, volume négatif, bougies incohérentes, date impossible, libellés en casse variable, pays et places hors périmètre, ancien fichier à ne pas lire. Ce ne sont **pas** des données réelles.

```bash
RAW_DIR=tests/fixtures/raw python aggregate.py      # base vide, puis relancé une seconde fois
```

Bilan du premier passage, puis du second (extrait du journal) :

```
étape    source         lues  rejetées  écrites   déjà là  statut         étape    source   écrites   déjà là
univers  wikipedia        20         5       30         0  SUCCES         univers  wikipedia      0        30
macro    fred             51         4       45         0  SUCCES         macro    fred           0        45
macro    bce               7         2        5         0  SUCCES         macro    bce            0         5
dolthub  dolthub          20         5       15         0  SUCCES         dolthub  dolthub        0        15
eodhd    eodhd            31         9       21         0  SUCCES         eodhd    eodhd          0        21
gdelt    gdelt            20         3       17         0  SUCCES         gdelt    gdelt          0        17
dataset  -                 0         0       31         0  SUCCES         dataset  -             31         0
```

Au second passage, rien n'est écrit et tout est « déjà là » : l'import est idempotent. `dataset_quotidien` contient 31 lignes (actif × jour) avec cours, macroéconomie disponible et sentiment du pays.

Extrait de `impacts.md` (source EODHD, règles qui ont touché au moins une ligne) :

| Étape | Règle | Fonction | Motif | Avant | Après | Rejetées | Valeurs modifiées | Détail |
|---|---|---|---|---:|---:|---:|---:|---|
| 02 nettoyé | R02 | `supprimer_doublons_exacts` | DOUBLON | 31 | 30 | 1 | 0 | même contenu sur toutes les colonnes |
| 02 nettoyé | R03 | `convertir_nombres` | LIGNE_CORROMPUE | 30 | 29 | 1 | 1 | 1 virgule décimale convertie |
| 02 nettoyé | R04 | `traiter_valeurs_manquantes` | VALEUR_MANQUANTE | 29 | 28 | 1 | 1 | 1 clôture ajustée marquée vide |
| 02 nettoyé | R05 | `rejeter_hors_domaine` | HORS_DOMAINE | 28 | 27 | 1 | 0 | prix > 0, volume >= 0 |
| 02 nettoyé | R06 | `rejeter_bougies_incoherentes` | INCOHERENCE_OHLC | 27 | 26 | 1 | 0 | plus bas <= ouverture, clôture <= plus haut |
| 03 homogène | R08 | `normaliser_dates` | DATE_INVALIDE | 26 | 25 | 1 | 1 | 1 date réécrite en ISO 8601 |
| 03 homogène | R12 | `harmoniser_tickers` | HORS_PERIMETRE | 25 | 24 | 1 | 2 | 2 tickers réécrits |
| 03 homogène | R16 | `supprimer_doublons_cle` | DOUBLON | 24 | 23 | 1 | 0 | clé : ticker, jour |
| 04 agrégé | R17 | `filtrer_periode` | - | 23 | 22 | 1 | 0 | jour >= 2021-01-01 |
| 04 agrégé | R18 | `relier_actifs` | ACTIF_INCONNU | 22 | 21 | 1 | 0 | inconnus : ZZZZ.US |

Rejets correspondants en base (`rejet_chargement`, exécution EODHD) : DOUBLON 2, LIGNE_CORROMPUE 1, VALEUR_MANQUANTE 1, HORS_DOMAINE 1, INCOHERENCE_OHLC 1, DATE_INVALIDE 1, HORS_PERIMETRE 1, ACTIF_INCONNU 1. Ces chiffres sont vérifiés par `tests/test_regles.py` et `tests/test_chargement.py`.
