-- Objectif : cours quotidiens (OHLCV) d'un symbole US sur une période,
--            pour le long historique de prix du modèle.
-- Base     : DoltHub post-no-preference/stocks (dialecte MySQL), table ohlcv.
-- Clé primaire de ohlcv : (date, act_symbol).
-- Paramètres, remplacés par sources/db_dolthub.py après validation :
--   symbole : ex. XOM (lettres, chiffres, point, tiret)
--   debut   : date incluse, AAAA-MM-JJ
--   fin     : date exclue,  AAAA-MM-JJ
-- Optimisation principale : la date (1re colonne de la clé primaire) est
-- comparée telle quelle à deux dates en littéral, sans fonction sur la
-- colonne, pour que le moteur parcoure seulement la plage de la clé.
-- Aussi : période courte (un an) par appel contre les délais du serveur ;
-- colonnes nommées (bonne pratique : format stable si la table évolue).
SELECT `date`, act_symbol, `open`, high, low, `close`, volume
FROM ohlcv
WHERE `date` >= '{debut}'
  AND `date` < '{fin}'
  AND act_symbol = '{symbole}'
ORDER BY `date`
