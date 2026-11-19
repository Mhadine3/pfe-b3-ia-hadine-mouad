# API REST : mise à disposition du jeu de données (C5)

API en **lecture seule** (FastAPI) sur la base PostgreSQL du projet. Elle sert au média (commanditaire fictif) les données agrégées, la table finale `dataset_quotidien`, les signaux du modèle et les trades simulés.

- Documentation interactive : `http://127.0.0.1:8000/docs` (Swagger UI) et `/redoc`
- Documentation au standard **OpenAPI 3.1** : [`docs/openapi.json`](openapi.json), régénérée par `python -m api.exporter_openapi` (sans base ni serveur)

## 1. Installation et lancement

```bash
pip install -r requirements.txt

# 1. Mot de passe du rôle lecture seule api_lecture (créé par db/schema.sql), une seule fois
psql -h localhost -U postgres -d pfe_signaux -c "\password api_lecture"
#    puis dans .env : DATABASE_URL_API=postgresql://api_lecture:<mot_de_passe>@localhost:5432/pfe_signaux

# 2. Créer au moins une clé (voir § 4) et coller son empreinte dans .env

# 3. Lancer
uvicorn api.main:app              # ajouter --reload en développement
```

| Variable (.env) | Rôle |
|---|---|
| `DATABASE_URL_API` | connexion avec le rôle `api_lecture` (lecture seule) |
| `API_CLES_LECTEUR`, `API_CLES_ADMIN` | empreintes SHA-256 des clés, `nom:empreinte` séparés par des virgules |
| `API_LIMITE_PAR_MINUTE` | requêtes par minute et par clé (120 par défaut) |
| `API_CORS_ORIGINES` | sites autorisés à appeler l'API depuis un navigateur (vide = aucun) |
| `API_DOSSIER_LOGS` | dossier du journal d'accès (défaut `logs/`) |

## 2. Routes

Toutes les routes sont en `GET`. Toutes les listes sont **paginées**.

| Route | Contenu | Filtres | Profil requis |
|---|---|---|---|
| `/sante` | état de la base, fraîcheur des données | | **public** |
| `/moi` | profil et nom de la clé envoyée | | lecteur |
| `/marches` | marchés de modélisation et nombre d'actifs | | lecteur |
| `/places` | places de cotation | | lecteur |
| `/secteurs` | secteurs GICS | | lecteur |
| `/indices` | indices et nombre de membres | | lecteur |
| `/pays` | pays du périmètre | | lecteur |
| `/actifs` | univers d'actifs | `marche`, `secteur`, `indice`, `place`, `type_actif` | lecteur |
| `/actifs/{ticker}` | un actif (404 s'il n'existe pas) | | lecteur |
| `/actifs/{ticker}/cours` | cours consolidés (source prioritaire, RG11) | `debut`, `fin` | lecteur |
| `/indicateurs` | indicateurs macro et énergie | `perimetre`, `frequence` | lecteur |
| `/indicateurs/{code}/observations` | valeurs d'un indicateur et date de disponibilité | `debut`, `fin` | lecteur |
| `/sentiment` | sentiment GDELT par pays et par jour | `pays`, `debut`, `fin` | lecteur |
| `/dataset` | table finale du modèle | `jour`, `debut`, `fin`, `marche`, `ticker`, `pays` | lecteur |
| `/signaux` | signaux explicables (vide tant qu'aucun modèle n'a tourné) | `ticker`, `jour`, `debut`, `fin`, `marche`, `decision` | lecteur |
| `/trades` | trades simulés (paper trading) | `ticker`, `debut`, `fin`, `ouvert` | lecteur |
| `/chargements` | journal des chargements, rejets par motif | `etape`, `statut`, `debut`, `fin` | **admin** |
| `/controles/ecarts-sources` | écarts de clôture entre EODHD et DoltHub | `ticker`, `debut`, `fin`, `ecart_min_pct` | **admin** |

Pagination : `limit` (1 à 1000, défaut 100) et `offset` (défaut 0). Chaque réponse de liste a la forme :

```json
{"total": 98450, "limit": 100, "offset": 0, "offset_suivant": 100, "elements": [ ... ]}
```

Dates au format ISO 8601 (`AAAA-MM-JJ`). Les identifiants internes de la base (`id_actif`, `id_modele`...) ne sont jamais renvoyés : un actif est désigné par son ticker.

## 3. Authentification et autorisation

**Authentification** : chaque requête envoie une clé d'API dans l'en-tête `X-API-Key`. Déclaré dans OpenAPI comme schéma de sécurité `apiKey` (`CleAPI`) et appliqué à toutes les routes sauf `/sante`.

**Autorisation** : deux profils ordonnés ; un admin a tous les droits d'un lecteur.

| Profil | Pour qui | Accès |
|---|---|---|
| `lecteur` | rédaction du média, notebooks d'analyse, entraînement du modèle | données consolidées, dataset, signaux, trades |
| `admin` | développeur, exploitation | en plus : journal des chargements, contrôle des écarts entre sources |

| Situation | Code |
|---|---|
| pas d'en-tête `X-API-Key`, ou clé inconnue | **401** (`WWW-Authenticate: ApiKey`) |
| clé valide, profil insuffisant (lecteur sur une route admin) | **403** |
| plus de `API_LIMITE_PAR_MINUTE` requêtes dans la minute (par clé ; par IP tronquée pour les essais sans clé valide) | **429** (`Retry-After`) |
| paramètre mal formé : date non ISO, `limit` > 1000, ticker en minuscules | **422** |
| filtre bien formé mais incohérent : code inconnu, `debut` après `fin` | **400**, avec les valeurs possibles |
| ticker ou indicateur inexistant | **404** |
| base injoignable | **503** |

Routes publiques, sans clé, par choix assumé :

| Route | Pourquoi publique | Ce qu'elle renvoie |
|---|---|---|
| `/sante` | un outil de supervision doit pouvoir vérifier le service sans détenir de clé | l'état de la base, le dernier jour du dataset, l'heure du dernier chargement réussi ; aucune donnée métier |
| `/docs`, `/redoc` | pages de documentation, pour qu'un client lise le contrat avant d'avoir sa clé | la description des routes et des schémas ; les exemples sont illustratifs |
| `/openapi.json` | le même contrat, au format OpenAPI, lu par les outils | idem : aucune donnée de la base |

La documentation n'expose aucune donnée : essayer une route depuis `/docs` (bouton **Authorize**) demande la clé comme n'importe quel appel. Toutes les autres routes exigent une clé.

### Pourquoi une clé d'API plutôt que JWT ou OAuth2

| Méthode | Pour | Contre, ici |
|---|---|---|
| **Clé d'API** (retenue) | simple, un en-tête, adaptée à des clients techniques connus (scripts du média, notebooks, entraînement) ; révocation immédiate en retirant l'empreinte | pas de durée de vie intégrée : compensé par la rotation (procédure T7 de `docs/rgpd.md`) |
| JWT | durée de vie, informations signées dans le jeton | demande une route de connexion, des comptes et des mots de passe à gérer, un secret de signature ; révocation avant expiration difficile. Inutile sans utilisateurs humains qui se connectent |
| OAuth2 | standard de délégation d'accès entre services tiers | serveur d'autorisation à opérer : disproportionné pour quelques clients internes |

Le cours le dit : le critère n'impose pas de méthode, il impose que l'accès soit restreint et la règle documentée. Le passage à JWT serait justifié si l'API s'ouvrait à des lecteurs humains du média, avec un compte chacun.

### Stockage des clés

- La clé (`pfe_` + 256 bits aléatoires, `secrets.token_urlsafe(32)`) est affichée **une seule fois** à sa création et n'est enregistrée nulle part.
- Le `.env` (exclu de Git) ne contient que son **empreinte SHA-256**, avec un nom technique non nominatif : `API_CLES_LECTEUR=media-redaction:3f5c…`. Une fuite du `.env` ne donne donc pas les clés.
- SHA-256 sans sel suffit ici car la clé est aléatoire et longue (256 bits) : impossible à retrouver par dictionnaire, contrairement à un mot de passe choisi par un humain (qui demanderait bcrypt ou Argon2).
- La comparaison se fait en temps constant (`hmac.compare_digest`).
- Révoquer une clé : retirer son entrée du `.env`, redémarrer l'API.

## 4. Créer une clé

```bash
python -m api.cles nouvelle --role lecteur --nom media-redaction
python -m api.cles nouvelle --role admin --nom developpeur
python -m api.cles liste           # noms et profils configurés
```

Sortie (exemple) :

```
1. Clé à transmettre au client (affichée une seule fois, à ne pas écrire dans le dépôt) :
   pfe_wvWZhHWy...
2. Entrée à ajouter dans .env, dans API_CLES_LECTEUR (séparer les entrées par des virgules) :
   API_CLES_LECTEUR=media-redaction:a22d3013...
3. Redémarrer l'API, puis tester :
   curl -H "X-API-Key: pfe_wvWZhHWy..." http://127.0.0.1:8000/moi
```

## 5. Exemples curl

```bash
CLE=pfe_...   # clé lecteur

curl http://127.0.0.1:8000/sante                                       # public, 200
curl -i http://127.0.0.1:8000/actifs                                   # 401 sans clé
curl -H "X-API-Key: $CLE" "http://127.0.0.1:8000/actifs?marche=ENERGIE&indice=CAC40"
curl -H "X-API-Key: $CLE" http://127.0.0.1:8000/actifs/TTE.PA
curl -H "X-API-Key: $CLE" "http://127.0.0.1:8000/actifs/TTE.PA/cours?debut=2026-01-02&fin=2026-11-16&limit=500"
curl -H "X-API-Key: $CLE" "http://127.0.0.1:8000/indicateurs/WTI/observations?debut=2026-10-01"
curl -H "X-API-Key: $CLE" "http://127.0.0.1:8000/sentiment?pays=FR&debut=2026-11-01"
curl -H "X-API-Key: $CLE" "http://127.0.0.1:8000/dataset?jour=2026-11-16&marche=ENERGIE"
curl -H "X-API-Key: $CLE" "http://127.0.0.1:8000/dataset?ticker=XOM.US&limit=1000&offset=1000"   # page 2
curl -H "X-API-Key: $CLE" "http://127.0.0.1:8000/signaux?decision=ACHAT&jour=2026-11-16"
curl -i -H "X-API-Key: $CLE" http://127.0.0.1:8000/chargements         # 403 : profil admin requis
curl -H "X-API-Key: $CLE_ADMIN" "http://127.0.0.1:8000/controles/ecarts-sources?ecart_min_pct=1"
```

Exemple de réponse (`/actifs/TTE.PA`) :

```json
{"ticker": "TTE.PA", "symbole": "TTE", "nom": "TotalEnergies", "type_actif": "ACTION",
 "code_place": "PA", "code_marche": "ENERGIE", "code_secteur": 10, "secteur": "Énergie",
 "indices": ["CAC40", "SX5E"]}
```

## 6. Sécurité (OWASP API Security Top 10)

| Risque | Mesure |
|---|---|
| API2 Authentification défaillante | toutes les routes de données dépendent de `exiger(...)` (déclaré au niveau du routeur, aucune route oubliée) ; un test vérifie que chaque route sauf `/sante` porte le schéma `CleAPI` ; les pages de documentation (`/docs`, `/redoc`, `/openapi.json`) sont publiques mais ne contiennent aucune donnée (section 3) |
| API5 Autorisation au niveau des fonctions | routes admin dans un routeur séparé, profil `admin` exigé : 403 sinon |
| API4 Consommation de ressources illimitée | pagination obligatoire (`limit` ≤ 1000) ; limitation de débit par clé (429) ; `statement_timeout` de 10 s sur chaque requête SQL |
| API3 Exposition excessive de propriétés | schémas de réponse Pydantic explicites (`api/schemas.py`) : seuls les champs déclarés sortent ; pas d'identifiant interne |
| API8 Mauvaise configuration | `debug=False` ; erreur imprévue → `500 {"detail": "Erreur interne du serveur."}` sans pile (détail dans le journal serveur) ; erreurs de base → 503 sans message technique ; en-têtes `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store`, `Content-Security-Policy` ; CORS fermé par défaut, `GET` seulement ; aucun secret par défaut dans le code. Lancer avec `--no-server-header` pour masquer la version du serveur |
| Injection SQL | requêtes **paramétrées** uniquement (`%s`, psycopg) : le texte SQL ne contient que des fragments écrits dans le code (`api/base.py`, classe `Filtres`) ; motifs (`pattern`) sur les codes et tickers |
| Écriture accidentelle | rôle `api_lecture` (SELECT seulement) **et** session ouverte avec `default_transaction_read_only=on` : un test vérifie qu'un `DELETE` est refusé |

En production, l'API serait placée derrière un proxy HTTPS (la clé ne doit pas circuler en clair).

## 7. Journal d'accès (RGPD)

Fichier `logs/api_acces.log`, une ligne par requête :

```
2026-11-17T15:04:49+0100 INFO GET /dataset 200 34ms profil=lecteur cle=media-redaction ip=127.0.0.0
```

- Écrit : date, méthode, chemin (sans les paramètres de requête), code, durée, profil, nom technique de la clé, **adresse IP tronquée** (IPv4 réduite au /24 : `203.0.113.42` → `203.0.113.0` ; IPv6 au /48).
- Jamais écrit : la clé, les paramètres, les corps de requête ou de réponse, l'IP complète.
- Un fichier par jour (`api_acces_AAAA-MM-JJ.log` pour les jours passés) : `db/purge_rgpd.py` supprime ceux de plus de **180 jours** (traitement T2 de `docs/rgpd.md`).

## 8. Tests

```bash
# Base PostgreSQL DÉDIÉE aux tests (son nom doit contenir « test ») : la fixture applique
# db/schema.sql, vide les tables de données et insère ses propres lignes.
export TEST_DATABASE_URL=postgresql://postgres:<mot_de_passe>@localhost:5432/pfe_signaux_test
# Si le serveur demande un mot de passe (cas par défaut sous Windows et macOS), donner aussi
# celui du rôle api_lecture : sinon les tests avec base échouent à la connexion.
export TEST_DATABASE_URL_API=postgresql://api_lecture:<mot_de_passe>@localhost:5432/pfe_signaux_test
python -m pytest tests/test_api.py
```

Sans `TEST_DATABASE_URL`, seuls les tests sans base tournent (documentation OpenAPI à jour et complète, clés, IP tronquée, 503) ; les autres sont ignorés. Couvert : 401 sans clé et clé fausse, 403 lecteur sur route admin, 200 sur chaque famille de routes, filtres, pagination bornée, 404 ticker inconnu, 422 date invalide et tentative d'injection, 400 filtre incohérent, 429, 500 sans pile, connexion en lecture seule, en-têtes, CORS, contenu du journal.
