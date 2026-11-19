# Veille

Une entrée par semaine : source, date, ce que j'en retiens.

## Semaine du 28 septembre 2026

**Source** : *Machine learning integration in cryptocurrency trading and its fintech implications*, Discover Artificial Intelligence, vol. 6, art. 217 (Springer, 2026) — https://link.springer.com/10.1007/s44163-025-00785-w

**Ce que j'en retiens** : revue systématique qui compare les modèles supervisés (prédire le prix) et l'apprentissage par renforcement (optimiser les décisions). Les méthodes d'ensemble améliorent la prédiction en marché volatil, mais la conformité réglementaire et l'éthique restent des angles morts. Même si l'article porte sur la crypto, la conclusion vaut pour mon projet : commencer par un modèle supervisé simple et explicable (XGBoost) avant d'aller plus loin.

## Semaine du 5 octobre 2026

**Source** : DoltHub, *Dolt and post-no-preference* (blog, 27 septembre 2024) — https://www.dolthub.com/blog/2024-09-27-dolt-post-no-preference/

**Ce que j'en retiens** : post-no-preference publie gratuitement sur DoltHub des bases SQL de marché (actions, options, résultats, taux), mises à jour quotidiennement, avec près de 16 000 symboles. On peut les interroger en SQL dans le navigateur ou les cloner en local. C'est ma source « base de données » : une vraie base externe versionnée, plutôt qu'un simple fichier.

## Semaine du 12 octobre 2026

**Source** : Google Cloud, *BigQuery release notes* — https://docs.cloud.google.com/bigquery/docs/release-notes

**Ce que j'en retiens** : BigQuery Graph est disponible depuis fin août 2026, et Google prévoit de réserver son traitement de graphe aux éditions Enterprise à partir d'avril 2027. Pour mon projet, l'important est que l'offre gratuite (1 To de requêtes par mois) suffit à interroger GDELT, à condition de filtrer sur les partitions et de ne lire que les colonnes utiles.

## Rattrapage, rédigé le 17 novembre 2026

Je n'ai pas tenu ma veille entre le 19 octobre et le 16 novembre. Plutôt que d'antidater des entrées, je regroupe ici les lectures faites pour rattraper ces semaines. Chaque source porte sa propre date de publication. À partir de la semaine du 23 novembre, je reprends une entrée par semaine.

### PostgreSQL 19 retardé, et fin de PostgreSQL 14

**Source** : Phoronix, *PostgreSQL 19 Running Behind Schedule Due To AI/LLM Burden* (30 octobre 2026), qui relaie le billet de Robert Haas, développeur de PostgreSQL — https://www.phoronix.com/news/PostgreSQL-19-Late ; annonce de PostgreSQL 19 RC 1 (15 octobre 2026) — https://www.postgresql.org/

**Ce que j'en retiens** : la version 19 sort en novembre au lieu d'octobre. Les outils d'IA génèrent beaucoup de rapports de bogues, et les relecteurs bénévoles n'arrivent plus à tous les vérifier à temps. Pour mon projet, l'information utile est ailleurs : PostgreSQL 14 ne reçoit plus de correctifs depuis le 12 novembre 2026. Je relève donc mon prérequis à PostgreSQL 15 ou plus (j'ai testé sur la 16) et je reste sur une version stable plutôt que sur la 19 toute neuve.

### XGBoost, SHAP et sentiment de l'actualité

**Source** : Ahmad, Hadiyanto, Sanjaya, *Explainable Multimodal Stock Price Forecasting Using a Hybrid LSTM–XGBoost Framework*, Ingénierie des Systèmes d'Information, vol. 31 n° 9 (en ligne le 30 septembre 2026) — https://doi.org/10.18280/isi.310914

**Ce que j'en retiens** : sur trois actions indonésiennes, XGBoost seul est le modèle le plus stable. Les prix et les indicateurs techniques expliquent l'essentiel des prédictions selon SHAP. Le sentiment de l'actualité ne réduit pas l'erreur sur le prix, mais il améliore un peu la prévision de la direction (hausse ou baisse). C'est cohérent avec mon choix de prédire un signal d'achat ou de vente plutôt qu'un prix, et de garder le sentiment GDELT comme variable d'appoint, à évaluer en ablation au bloc 2.

### Sentiment, XGBoost et validation walk-forward

**Source** : Jain et Kaur, *Zero-Shot LLM Sentiment and Reasoning Feature Extraction for Stock Market Prediction: A Multi-Stock XGBoost Framework with SHAP Explainability*, BEDAIML 2026, Atlantis Press (4 juin 2026) — https://doi.org/10.2991/978-94-6239-697-5_34

**Ce que j'en retiens** : les auteurs combinent des variables de sentiment et 26 indicateurs techniques dans un classifieur XGBoost, évalué en walk-forward, avec SHAP pour expliquer. Retirer les variables de sentiment fait perdre quelques points de précision. Je retiens surtout la méthode d'évaluation : la validation walk-forward chronologique est la bonne pratique, et c'est celle que je prévois. Une simple découpe aléatoire ferait fuir le futur dans l'entraînement.

### AI Act : le report des obligations « haut risque »

**Source** : donneespersonnelles.fr, *Omnibus numérique IA* (règlement (UE) 2026/1744, entré en vigueur le 27 juillet 2026) — https://donneespersonnelles.fr/omnibus-numerique-ia

**Ce que j'en retiens** : les obligations des systèmes d'IA à haut risque de l'annexe III sont repoussées du 2 août 2026 au 2 décembre 2027. Mon système produit des signaux pédagogiques et des trades simulés, sans décision sur des personnes (ni crédit, ni emploi). Il n'entre donc pas dans l'annexe III. L'explicabilité des signaux reste un choix de conception, et elle me servira à documenter le modèle au bloc 2.

### Sécurité des API : l'OWASP Top 10 reste la référence

**Source** : Qualysec, *API Security Standards* (10 septembre 2026) — https://qualysec.com/api-security-standards/

**Ce que j'en retiens** : l'article cite des études de 2026 selon lesquelles la grande majorité des attaques d'API exploitent des failles de l'OWASP API Security Top 10 (édition 2023, toujours en vigueur). Ce sont des erreurs connues, pas des attaques inédites. Cela conforte mes choix pour l'API : authentification par clé et profils (401 et 403), pagination bornée et limite de débit, réponses sans champ interne, connexion en lecture seule.
