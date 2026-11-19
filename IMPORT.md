# Création de la base et import des données

Compétence C4, critères 2, 5, 6 et 7 : la base est créée depuis le MPD (`db/schema.sql`), l'import insère les données agrégées, il est **idempotent** (relancé, il ne crée aucun doublon), et cette documentation donne les dépendances, les commandes et l'ordre d'exécution.

Règles de nettoyage appliquées pendant l'import : [`docs/regles_nettoyage.md`](docs/regles_nettoyage.md). Modèle de données : [`docs/modele_donnees.md`](docs/modele_donnees.md).

## 1. Dépendances

| Outil | Version | Rôle |
|---|---|---|
| Python | 3.10 ou plus | scripts `extract.py` et `aggregate.py` |
| PostgreSQL | 15 ou plus (testé en 16 et 18 ; la 14 n'a plus de correctifs depuis le 12 nov. 2026) | la base ; `createdb` et `psql` sont livrés avec le serveur |
| Paquets Python | `requirements.txt` | `pandas` (chaîne d'agrégation), `psycopg[binary]` (pilote PostgreSQL), `python-dotenv` (.env), `pytest` (tests) |

```bash
python -m venv .venv
source .venv/bin/activate            # Windows : .venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Ordre d'exécution

```
createdb  ──►  .env (DATABASE_URL)  ──►  python extract.py  ──►  python aggregate.py  ──►  vérifications
```

### Étape 1 : créer la base vide

```bash
createdb -h localhost -U postgres pfe_signaux
```

Windows : `createdb` est dans `C:\Program Files\PostgreSQL\16\bin\` (ou dans pgAdmin : clic droit sur *Databases* → *Create*). Le schéma n'est pas à appliquer à la main : `aggregate.py` exécute `db/schema.sql` à chaque lancement (il est rejouable : `IF NOT EXISTS`, `ON CONFLICT DO NOTHING`). Pour l'appliquer seul :

```bash
psql "postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux" -v ON_ERROR_STOP=1 -f db/schema.sql
```

### Étape 2 : renseigner `.env`

```bash
cp .env.example .env                 # Windows : copy .env.example .env
```

Puis, dans `.env` :

```
DATABASE_URL=postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux
```

| Variable | Obligatoire | Rôle |
|---|---|---|
| `DATABASE_URL` | oui (sauf `--sans-base`) | connexion de l'import, avec un utilisateur qui peut créer des tables |
| `RAW_DIR` | non (défaut `data/raw`) | dossier des fichiers bruts lus ; `tests/fixtures/raw` pour les données de test |
| `ETAPES_DIR` | non (défaut `data/etapes`) | dossier des fichiers intermédiaires 01 à 05 |
| `TEST_DATABASE_URL` | non | serveur utilisé par les tests de chargement (section 5) |

Le `.env` n'est jamais versionné (`.gitignore`).

### Étape 3 : collecter les données brutes

```bash
python extract.py                    # écrit data/raw/<source>/<AAAAMMJJTHHMMSS>_<nom>.csv
```

Sans clé ni compte Google, les sources fichier, scraping et base de données fonctionnent ; voir le README pour EODHD et BigQuery.

### Étape 4 : agréger et importer

```bash
python aggregate.py                          # toutes les étapes, historique depuis 2021-01-01
python aggregate.py --depuis 2024-01-01      # historique plus court
python aggregate.py univers macro dataset    # seulement certaines étapes
python aggregate.py --sans-base              # la chaîne et ses fichiers, sans importer
```

Le script lit le **dernier** fichier brut de chaque source (pour FRED, le dernier de chaque série). Les étapes s'exécutent toujours dans cet ordre, quel que soit l'ordre donné :

| Étape | Sources lues | Tables écrites |
|---|---|---|
| `univers` | wikipedia | `actif`, `composition_indice` |
| `macro` | fred, bce | `observation_indicateur` |
| `dolthub` | dolthub | `cours_quotidien` (source dolthub) |
| `eodhd` | eodhd | `cours_quotidien` (source eodhd) |
| `gdelt` | gdelt | `sentiment_quotidien` |
| `dataset` | la base | `dataset_quotidien` (vue matérialisée, table finale du modèle) |

`univers` passe en premier : un cours n'est importé que si son actif existe. `dataset` passe en dernier : il recalcule la table finale à partir de tout ce qui a été importé (`REFRESH MATERIALIZED VIEW CONCURRENTLY`, l'API continue de lire pendant le calcul) et l'exporte dans `data/etapes/<run_id>/05_final/dataset_quotidien.csv`.

**Enchaînement pour chaque source** (détail dans `docs/regles_nettoyage.md`) :

1. une ligne `EN_COURS` est créée dans `execution_chargement` ;
2. la chaîne 01 brut → 02 nettoyé → 03 homogène → 04 agrégé → 05 final s'exécute, un fichier par étape dans `data/etapes/<run_id>/` ;
3. le fichier final est copié dans une table temporaire (`COPY`), puis inséré par une seule requête `INSERT … ON CONFLICT` sur la clé naturelle, dans une transaction ;
4. la ligne d'exécution passe à `SUCCES` (ou `ECHEC`, avec le message) avec les lignes lues, écrites, déjà présentes ; les rejets par motif vont dans `rejet_chargement`.

Une source en échec (fichier absent, erreur imprévue) est journalisée et annulée ; les autres continuent.

**Sorties** :

| Où | Contenu |
|---|---|
| console et `logs/agregation_<run_id>.log` | déroulé, règles qui ont rejeté des lignes, bilan final |
| `data/etapes/<run_id>/` | `01_brut/` à `05_final/`, `rejets/<source>.csv`, `impacts.csv`, `impacts.md` |
| base | `execution_chargement`, `rejet_chargement` |

**Code de sortie** : `0` tout a réussi ; `1` au moins une source a échoué ; `2` arrêt avant de commencer (`DATABASE_URL` absente, base injoignable, schéma refusé).

## 3. Vérifications

```bash
psql -h localhost -U postgres -d pfe_signaux      # même commande sous Windows ; le mot de passe est demandé
```

```sql
-- Le journal des deux dernières exécutions de chaque étape
SELECT id_execution, etape, code_source, statut, lignes_lues, lignes_ecrites, lignes_deja_presentes
FROM execution_chargement ORDER BY id_execution DESC LIMIT 14;

-- Les rejets par motif
SELECT e.etape, e.code_source, r.code_motif, r.nb_lignes
FROM rejet_chargement r JOIN execution_chargement e USING (id_execution)
ORDER BY e.id_execution DESC, r.code_motif;

-- Aucun doublon (doit renvoyer 0 ligne)
SELECT id_actif, jour, code_source, count(*) FROM cours_quotidien
GROUP BY 1, 2, 3 HAVING count(*) > 1;

-- La table finale du modèle
SELECT count(*), min(jour), max(jour), count(vix) AS avec_vix, count(ton_moyen) AS avec_sentiment
FROM dataset_quotidien;
```

## 4. Relance

- **Relancer est sans risque** : `python aggregate.py` peut être lancé autant de fois que voulu. Avec les mêmes fichiers bruts, aucune table ne reçoit de nouvelle ligne : pour les 6 sources, `lignes_ecrites = 0` et tout est compté en `lignes_deja_presentes`. L'étape `dataset` affiche toujours ses 31 lignes (données de test) : elle recalcule la vue `dataset_quotidien`, sans rien ajouter aux tables.
- **Après une nouvelle collecte** : les nouvelles lignes sont insérées, les valeurs révisées par la source sont mises à jour (clôture ajustée, série macro révisée, sentiment du dernier jour), une appartenance qui a disparu d'un indice est close (`date_fin`), jamais supprimée.
- **Après un échec** : corriger la cause (le message est dans le journal et dans `execution_chargement.message`) et relancer, éventuellement seulement l'étape concernée suivie de `dataset` : `python aggregate.py eodhd dataset`.
- **Repartir de zéro** : `dropdb -h localhost -U postgres pfe_signaux` puis reprendre à l'étape 1.

## 5. Tester l'import sur les données de test

`tests/fixtures/raw/` contient de petits fichiers bruts au format exact de `data/raw`, avec des défauts volontaires (doublons, ligne tronquée, `.`, dates mixtes, libellés en casse variable, prix négatif, bougie incohérente…). Pour rejouer la chaîne complète dessus, dans une base de test :

```bash
createdb -h localhost -U postgres pfe_signaux_test
# Linux/macOS
RAW_DIR=tests/fixtures/raw DATABASE_URL=postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux_test python aggregate.py
# Windows (PowerShell)
$env:RAW_DIR="tests/fixtures/raw"; $env:DATABASE_URL="postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux_test"; python aggregate.py
Remove-Item Env:RAW_DIR, Env:DATABASE_URL     # sinon la session PowerShell garde ces valeurs
```

Tests automatiques :

```bash
python -m pytest tests/test_regles.py         # règles et chaîne, sans base
TEST_DATABASE_URL=postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux_test python -m pytest
```

`tests/test_chargement.py` crée sur ce serveur une base temporaire `pfe_test_<aléatoire>`, y charge les fixtures **deux fois**, vérifie qu'aucune ligne n'est en double, que le journal du second passage indique 0 ligne écrite, que les rejets par motif sont en base et que `dataset_quotidien` est rempli, puis supprime la base. Sans `TEST_DATABASE_URL` ni `DATABASE_URL`, ces tests sont ignorés.
