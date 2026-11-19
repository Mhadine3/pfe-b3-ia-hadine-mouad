-- Objectif : cours quotidiens (OHLCV) de quelques symboles US sur un mois,
--            pour le long historique de prix du modèle.
-- Base     : DoltHub post-no-preference/stocks (dialecte MySQL), table ohlcv.
-- Clé primaire de ohlcv : (date, act_symbol).
-- Paramètres, remplacés par sources/db_dolthub.py après validation :
--   jours    : jours ouvrés du mois, ex. '2024-06-03', '2024-06-04', ... (vraies dates)
--   symboles : ex. 'XOM', 'CVX' (format strict vérifié)
-- Optimisation principale : des valeurs EXACTES pour les deux colonnes de la
-- clé primaire. Le moteur Dolt fait alors des recherches directes dans la clé
-- au lieu de parcourir une plage de dates, très lente sur cette table
-- (mesures dans docs/requetes_sql.md et docs/mesures_requetes.md).
-- Aussi : un mois par appel (délai du serveur et limite de lignes de l'API) ;
-- colonnes nommées (bonne pratique : format stable si la table évolue).
SELECT `date`, act_symbol, `open`, high, low, `close`, volume
FROM ohlcv
WHERE `date` IN ({jours})
  AND act_symbol IN ({symboles})
ORDER BY `date`, act_symbol
