# RGPD : registre des traitements et procédures de tri

Compétence C4, critères 8 (registre), 9 (procédures de tri) et 10 (traitements de conformité, avec leur mode et leur fréquence). Responsable du traitement : HADINE Mouad, développeur du projet, qui décide des finalités et des moyens. Commanditaire : un média financier éducatif (fictif).

## 1. Le projet traite-t-il des données personnelles ?

**Dans les données métier, non. Dans l'exploitation (journaux, accès à l'API), oui, de façon limitée.** Une donnée personnelle est toute information se rapportant à une personne physique identifiée ou identifiable, directement ou non (nom, identifiant, e-mail, **adresse IP**).

### Justification, source par source

| Source | Ce qui est conservé | Personne physique ? |
|---|---|---|
| EODHD | ticker, date, prix, volume | non : instruments financiers |
| FRED, BCE | séries macroéconomiques agrégées (VIX, pétrole, gaz, taux, inflation) | non : statistiques publiques nationales |
| Wikipedia | indice, ticker, nom d'entreprise, secteur | non : personnes morales. Les colonnes qui pourraient en désigner (dirigeants, sièges) ne sont pas extraites |
| DoltHub | date, symbole, prix, volume | non |
| GDELT | par pays et par jour : nombre d'événements, de mentions, ton moyen, score Goldstein | non : agrégat national |

Les **personnes morales** (Apple, TotalEnergies) ne sont pas protégées par le RGPD.

### Points de vigilance

| Point | Risque | Mesure |
|---|---|---|
| GDELT `Actor1Name`, `Actor2Name` | noms de personnes impliquées dans un événement (chefs d'État, dirigeants, particuliers) | colonnes **jamais lues** (projection explicite de la requête BigQuery, pas de `SELECT *`) ; le fichier brut ne contient que l'agrégat par pays et par jour |
| GDELT `SOURCEURL` | l'URL d'un article peut contenir le nom d'une personne (`/arrestation-de-jean-dupont`) | **jamais lue** : la requête de collecte (`sql/gdelt_sentiment_quotidien.sql`) ne la sélectionne pas, elle n'est ni dans le fichier brut ni dans la base. Le contrôle T5 alerte si elle apparaît un jour dans `data/raw/gdelt` |
| Adresses IP et journaux de l'API | l'IP d'un client de l'API est une donnée personnelle | l'API n'écrit qu'une **IP tronquée** (IPv4 réduite au /24 : `203.0.113.42` → `203.0.113.0` ; IPv6 au /48, `api/journal.py`) : c'est une minimisation, pas une anonymisation (un réseau peut encore désigner un petit groupe de personnes), donc la donnée reste traitée comme personnelle ; durée de conservation limitée (T2), accès restreint ; pas de journalisation des corps de requête, des paramètres ni des clés |
| Comptes ou jetons de l'API (US7) | un jeton peut être rattaché à un utilisateur nommé | identifiant technique non nominatif (ex. `media-redaction`), jamais d'e-mail ; jetons dans `.env` |
| Clés d'API (EODHD, GCP) | pas des données personnelles, mais des **secrets** liés au compte de l'auteur | dans `.env`, exclu de Git (`.gitignore`) ; `.env.example` sans valeur réelle ; révocation en cas de fuite |
| Journal des chargements | pourrait contenir un nom d'utilisateur ou un chemin `/home/<nom>` | on n'enregistre que des chemins **relatifs** (`data/raw/...`) et aucun utilisateur système |
| User-Agent du scraping | contient le dépôt GitHub de l'auteur | donnée de l'auteur, communiquée volontairement à Wikipedia comme le demande sa politique : pas un traitement de données de tiers |

---

## 2. Registre des traitements

Un traitement par usage réel. Les traitements T-A et T-B ne portent sur aucune donnée personnelle : ils sont inscrits pour montrer que la question a été posée et pour fixer leurs durées de conservation.

| | T-A Collecte des sources | T-B Base de données et modèle | T-C Journaux d'exploitation et API |
|---|---|---|---|
| **Finalité** | rapatrier chaque jour prix, macroéconomie, compositions d'indices et sentiment pour produire le signal | agréger, historiser et servir le jeu de données, entraîner les modèles, stocker signaux et trades simulés | tracer les chargements (qualité, reprise sur erreur) ; sécuriser l'API et diagnostiquer ses erreurs |
| **Base légale** | sans objet (aucune donnée personnelle) | sans objet | intérêt légitime : sécurité du service |
| **Catégories de données** | données de marché, statistiques publiques, agrégats d'actualité par pays ; aucune donnée personnelle | idem, plus signaux et trades simulés ; aucune donnée personnelle | journal des chargements : aucune donnée personnelle ; journaux de l'API : **adresse IP tronquée** (/24 en IPv4, /48 en IPv6 ; l'adresse complète n'est jamais écrite), horodatage, route appelée (sans paramètres), code de réponse, durée, profil et nom technique de la clé |
| **Personnes concernées** | aucune | aucune | utilisateurs de l'API (rédaction du média, développeur) |
| **Destinataires** | le développeur ; fournisseurs : EODHD, FRED, BCE, Wikipedia, DoltHub, Google (BigQuery, qui voit les requêtes, pas les résultats stockés) | développeur, API (rôle `api_lecture`), rédaction du média via l'API, jury | développeur uniquement ; aucun transfert à un tiers |
| **Transfert hors UE** | requêtes vers des services américains (EODHD, FRED, DoltHub, Google) : aucune donnée personnelle transmise | aucun (base locale ou hébergeur choisi en UE) | aucun |
| **Durée de conservation** | `data/raw` : **90 jours**, puis suppression ou archive zip gardée **365 jours** (les fichiers sont re-téléchargeables) | données métier : durée du projet (historique nécessaire au modèle) ; journal des chargements : **12 mois** | journaux de l'API : **180 jours** (6 mois, bas de la fourchette recommandée par la CNIL pour les journaux de sécurité) ; autres journaux (collecte, agrégation) : **365 jours** |
| **Mesures de sécurité** | clés dans `.env` hors Git ; HTTPS ; projection de colonnes (pas de `Actor*Name`, pas d'URL) | base en local, accès par mot de passe ; rôle `api_lecture` en lecture seule (`default_transaction_read_only`) ; aucun mot de passe dans le dépôt ; contraintes d'intégrité | IP tronquée dès l'écriture (/24, /48) ; accès au dossier `logs/` limité au compte du développeur ; API authentifiée (clé d'API, US7) ; pas de journalisation des corps de requête, des paramètres ni des clés ; purge automatique |

---

## 3. Procédures de tri

Format du cours : quoi (colonne par colonne), quand, comment, par qui, à quel rythme.

| # | Quoi | Quand | Comment | Par qui | Rythme |
|---|---|---|---|---|---|
| T1 | `data/raw/**` : fichiers bruts, toutes colonnes | fichier modifié il y a plus de 90 jours | **suppression**, ou **archivage** en zip dans `data/archive/` (option `--archiver`) ; archives supprimées après 365 jours | script `db/purge_rgpd.py`, planifié | chaque nuit, 3 h 30 |
| T1 | `data/etapes/<run_id>/**` : fichiers intermédiaires de l'agrégation (`01_brut` à `05_final`, `rejets`, `impacts`), qui contiennent des copies des fichiers bruts | exécution de plus de 90 jours (date lue dans le nom `<run_id>`) | **suppression** du dossier d'exécution entier, jamais archivé (il se régénère avec `aggregate.py`) ; dossier `ETAPES_DIR` du `.env` s'il est défini | script `db/purge_rgpd.py`, planifié | chaque nuit, 3 h 30 |
| T2 | `logs/api*.log` : IP tronquée (/24), horodatage, route, code, nom technique de la clé | plus de 180 jours | **suppression** du fichier | script `db/purge_rgpd.py`, planifié | chaque nuit |
| T3 | `logs/*.log` hors API : journaux de collecte, d'agrégation et de la purge (un fichier par mois, `purge_rgpd_AAAA-MM.log`, pour qu'il vieillisse et soit lui aussi supprimé) | plus de 365 jours | **suppression** | script `db/purge_rgpd.py`, planifié | chaque nuit |
| T4 | table `execution_chargement` (toutes colonnes) et `rejet_chargement` (par cascade) | `debut` plus ancien que 12 mois | **suppression** SQL (`DELETE`, `ON DELETE CASCADE`) | script `db/purge_rgpd.py`, planifié | chaque nuit |
| T5 | en-têtes des fichiers bruts `eodhd`, `wikipedia`, `dolthub`, `gdelt` (FRED et BCE ne sont pas contrôlés : CSV gardés tels que publiés, au format imposé par le fournisseur, séries statistiques nationales sans aucune personne) | à chaque exécution du script | **contrôle** : toute colonne absente de la liste autorisée (ex. `Actor1Name`, `SOURCEURL`, `url_source`) déclenche une alerte et un code de sortie 1 ; le fichier fautif est supprimé à la main puis la requête de collecte corrigée | script (détection) puis développeur (correction) | chaque nuit + à chaque modification d'une requête de collecte |
| T6 | IP tronquée d'un utilisateur de l'API dans `logs/api*.log` | sur **demande d'effacement** ou d'accès d'une personne | la personne donne son adresse IP ; on calcule sa forme tronquée (`python -c "from api.journal import ip_tronquee; print(ip_tronquee('203.0.113.42'))"` → `203.0.113.0`), puis on cherche `grep "ip=203.0.113.0" logs/api*.log` (Windows : `findstr "ip=203.0.113.0" logs\api*.log`) ; réponse sous un mois ; effacement : remplacement de `ip=203.0.113.0` par `ip=0.0.0.0` dans les fichiers concernés, avec `sed -i 's/ip=203\.0\.113\.0$/ip=0.0.0.0/' logs/api*.log` (Linux ; macOS : `sed -i ''`) ou, sous Windows PowerShell, `Get-ChildItem logs\api*.log | ForEach-Object { (Get-Content $_) -replace 'ip=203\.0\.113\.0$', 'ip=0.0.0.0' | Set-Content $_ }`. La réponse précise que le journal ne contient que le réseau /24, pas l'adresse complète | développeur, action manuelle documentée ici | à la demande |
| T7 | clés d'API et mots de passe dans `.env` | fuite suspectée, départ d'un utilisateur, fin du projet | **révocation** chez le fournisseur (EODHD, GCP), nouveau mot de passe `api_lecture`, mise à jour de `.env` | développeur, manuel | à l'événement, et contrôle à chaque fin de sprint |
| T8 | dépôt Git | avant chaque `git push` | vérification qu'aucun `.env`, `data/` ni `logs/` n'est suivi (`git status`, `.gitignore`) | développeur, manuel | à chaque push |

### Le script `db/purge_rgpd.py`

```bash
python db/purge_rgpd.py --dry-run     # affiche ce qui serait supprimé, ne touche à rien
python db/purge_rgpd.py               # applique T1 (data/raw et data/etapes) à T5
python db/purge_rgpd.py --archiver    # T1 : archive au lieu de supprimer
python db/purge_rgpd.py --raw-jours 30 --logs-api-jours 90 --journal-mois 6   # durées modifiables
```

`--raw-jours` vaut pour `data/raw` **et** `data/etapes` : les copies des fichiers bruts faites par l'agrégation ne vivent pas plus longtemps que les originaux. `--archiver` ne concerne que `data/raw` : les dossiers d'étapes sont toujours supprimés.

Il lit `DATABASE_URL` dans `.env` (sans elle, T4 est ignoré avec un message) et sort en code 1 si une alerte T5 ou une erreur de base survient : le planificateur peut le signaler.

### Planification

Linux / macOS (`crontab -e`) :

```cron
30 3 * * * cd /chemin/du/projet && .venv/bin/python db/purge_rgpd.py
```

Windows (invite de commandes, une fois) :

```bat
schtasks /Create /SC DAILY /ST 03:30 /TN "PFE purge RGPD" /TR "cmd /c cd /d C:\chemin\du\projet && .venv\Scripts\python.exe db\purge_rgpd.py"
```

Vérifier : `crontab -l`, ou `schtasks /Query /TN "PFE purge RGPD"`. Le script écrit lui-même sa sortie dans `logs/purge_rgpd_AAAA-MM.log` (sauf en `--dry-run`).

---

## 4. Traitements de conformité : mode et fréquence

| Traitement | Mode | Fréquence |
|---|---|---|
| T1 purge ou archivage des données brutes (`data/raw`), purge des fichiers d'étapes (`data/etapes`) | automatisé (script planifié) | quotidienne |
| T2 purge des journaux de l'API | automatisé | quotidienne |
| T3 purge des autres journaux | automatisé | quotidienne |
| T4 purge du journal des chargements | automatisé | quotidienne |
| T5 contrôle des colonnes collectées | automatisé (détection) + manuel (correction) | quotidienne, et à chaque changement de requête |
| T6 demande d'accès ou d'effacement | manuel, procédure ci-dessus | à la demande, réponse sous un mois |
| T7 rotation des secrets | manuel | à l'événement ; revue à chaque fin de sprint |
| T8 contrôle du dépôt avant publication | manuel | à chaque push |
| Revue de ce registre | manuel | à chaque nouvelle source ou nouvelle colonne, et au moins une fois par sprint |
