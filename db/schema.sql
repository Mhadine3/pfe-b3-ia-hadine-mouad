-- Base du projet : signaux de trading explicables par IA (PostgreSQL)
-- Modèle détaillé : docs/modele_donnees.md
-- Script rejouable : aggregate.py l'applique à chaque lancement.

-- ---------------------------------------------------------------------------
-- Référentiels
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS source (
    source_id      SMALLINT PRIMARY KEY,
    code           TEXT NOT NULL UNIQUE,
    nature         TEXT NOT NULL,
    nom            TEXT NOT NULL,
    priorite_cours SMALLINT  -- 1 = préférée quand deux sources donnent le même cours
);

CREATE TABLE IF NOT EXISTS marche (
    marche_id SMALLINT PRIMARY KEY,
    code      TEXT NOT NULL UNIQUE,
    libelle   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pays (
    code_fips CHAR(2) PRIMARY KEY,  -- codes utilisés par GDELT (GM = Allemagne)
    code_iso  CHAR(2) NOT NULL UNIQUE,
    nom       TEXT NOT NULL,
    zone_euro BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS secteur (
    secteur_id SMALLINT PRIMARY KEY,
    libelle    TEXT NOT NULL UNIQUE  -- nomenclature GICS, 11 secteurs
);

CREATE TABLE IF NOT EXISTS indice (
    indice_id SMALLINT PRIMARY KEY,
    code      TEXT NOT NULL UNIQUE,
    nom       TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Actifs et composition des indices
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS actif (
    actif_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticker          TEXT NOT NULL UNIQUE,  -- format EODHD : AAPL.US, TTE.PA, ADS.XETRA
    symbole_dolthub TEXT UNIQUE,           -- US uniquement ; BRK.B côté DoltHub, BRK-B.US côté EODHD
    nom             TEXT NOT NULL,
    type_actif      TEXT NOT NULL CHECK (type_actif IN ('action', 'etf')),
    bourse          TEXT NOT NULL,
    devise          CHAR(3) NOT NULL,
    code_pays       CHAR(2) NOT NULL REFERENCES pays,  -- pays de cotation
    secteur_id      SMALLINT REFERENCES secteur,
    marche_id       SMALLINT NOT NULL REFERENCES marche
);
CREATE INDEX IF NOT EXISTS idx_actif_marche ON actif (marche_id);

CREATE TABLE IF NOT EXISTS composition_indice (
    indice_id            SMALLINT NOT NULL REFERENCES indice,
    actif_id             INTEGER  NOT NULL REFERENCES actif,
    premiere_observation DATE NOT NULL,
    derniere_observation DATE NOT NULL,
    PRIMARY KEY (indice_id, actif_id),
    CHECK (derniere_observation >= premiere_observation)
);

-- ---------------------------------------------------------------------------
-- Cours et opérations sur titres
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cours_quotidien (
    actif_id      INTEGER  NOT NULL REFERENCES actif,
    date_cours    DATE     NOT NULL,
    source_id     SMALLINT NOT NULL REFERENCES source,
    ouverture     NUMERIC(14, 4) NOT NULL CHECK (ouverture > 0),
    haut          NUMERIC(14, 4) NOT NULL CHECK (haut > 0),
    bas           NUMERIC(14, 4) NOT NULL CHECK (bas > 0),
    cloture       NUMERIC(14, 4) NOT NULL CHECK (cloture > 0),
    cloture_ajustee NUMERIC(18, 6),        -- splits et dividendes ; NULL tant que non calculée
    volume          BIGINT CHECK (volume >= 0),  -- tel que fourni par la source
    volume_ajuste   BIGINT CHECK (volume_ajuste >= 0),
    PRIMARY KEY (actif_id, date_cours, source_id),
    CHECK (haut >= bas)
);
CREATE INDEX IF NOT EXISTS idx_cours_date ON cours_quotidien (date_cours);
CREATE INDEX IF NOT EXISTS idx_cours_source_date ON cours_quotidien (source_id, date_cours);

CREATE TABLE IF NOT EXISTS evenement_titre (
    actif_id    INTEGER NOT NULL REFERENCES actif,
    date_effet  DATE    NOT NULL,
    type_evenement TEXT NOT NULL CHECK (type_evenement IN ('split', 'dividende')),
    valeur      NUMERIC(18, 9) NOT NULL CHECK (valeur > 0),  -- ratio du split ou montant du dividende
    source_id   SMALLINT NOT NULL REFERENCES source,
    PRIMARY KEY (actif_id, date_effet, type_evenement)
);

-- ---------------------------------------------------------------------------
-- Macroéconomie et énergie
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS indicateur (
    indicateur_id SMALLINT PRIMARY KEY,
    code          TEXT NOT NULL UNIQUE,
    libelle       TEXT NOT NULL,
    unite         TEXT NOT NULL,
    frequence     TEXT NOT NULL CHECK (frequence IN ('quotidienne', 'mensuelle')),
    zone          TEXT NOT NULL,
    source_id     SMALLINT NOT NULL REFERENCES source,
    -- délai estimé avant que la valeur soit connue : évite de faire apprendre
    -- au modèle une donnée qui n'était pas encore publiée à la date du signal
    delai_publication_jours SMALLINT NOT NULL CHECK (delai_publication_jours >= 0)
);

CREATE TABLE IF NOT EXISTS observation_indicateur (
    indicateur_id    SMALLINT NOT NULL REFERENCES indicateur,
    date_observation DATE NOT NULL,
    valeur           NUMERIC(14, 4) NOT NULL,
    PRIMARY KEY (indicateur_id, date_observation)
);

-- ---------------------------------------------------------------------------
-- Sentiment de l'actualité (GDELT, agrégé par pays et par jour)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sentiment_quotidien (
    code_pays       CHAR(2) NOT NULL REFERENCES pays,
    date_sentiment  DATE    NOT NULL,
    nb_evenements   BIGINT  NOT NULL CHECK (nb_evenements > 0),
    nb_mentions     BIGINT  NOT NULL CHECK (nb_mentions >= 0),
    ton_moyen       NUMERIC(8, 4) NOT NULL,  -- pondéré par le nombre de mentions
    goldstein_moyen NUMERIC(8, 4) NOT NULL,
    PRIMARY KEY (code_pays, date_sentiment)
);

-- ---------------------------------------------------------------------------
-- Résultats du modèle (tables remplies à l'étape suivante du projet)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS modele (
    modele_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nom        TEXT NOT NULL,
    version    TEXT NOT NULL,
    marche_id  SMALLINT REFERENCES marche,  -- NULL = modèle global
    entraine_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (nom, version)
);

CREATE TABLE IF NOT EXISTS signal (
    signal_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actif_id    INTEGER NOT NULL REFERENCES actif,
    modele_id   INTEGER NOT NULL REFERENCES modele,
    date_signal DATE    NOT NULL,
    direction   TEXT    NOT NULL CHECK (direction IN ('achat', 'vente', 'neutre')),
    probabilite NUMERIC(5, 4) NOT NULL CHECK (probabilite BETWEEN 0 AND 1),
    explication JSONB,  -- contributions des variables au signal
    UNIQUE (actif_id, modele_id, date_signal)
);

CREATE TABLE IF NOT EXISTS trade_simule (
    trade_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    signal_id    BIGINT NOT NULL UNIQUE REFERENCES signal,
    date_entree  DATE NOT NULL,
    prix_entree  NUMERIC(14, 4) NOT NULL CHECK (prix_entree > 0),
    date_sortie  DATE,
    prix_sortie  NUMERIC(14, 4) CHECK (prix_sortie > 0),
    CHECK (date_sortie IS NULL OR date_sortie >= date_entree)
);

-- ---------------------------------------------------------------------------
-- Traçabilité des chargements
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS execution_chargement (
    execution_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    etape        TEXT NOT NULL,
    source_id    SMALLINT REFERENCES source,
    debut        TIMESTAMPTZ NOT NULL,
    fin          TIMESTAMPTZ NOT NULL,
    statut       TEXT NOT NULL CHECK (statut IN ('ok', 'partiel', 'echec')),
    nb_lus       BIGINT NOT NULL DEFAULT 0,
    nb_rejetes   BIGINT NOT NULL DEFAULT 0,
    nb_ecrits    BIGINT NOT NULL DEFAULT 0,
    rejets       JSONB NOT NULL DEFAULT '{}',  -- nombre de lignes rejetées par motif
    message      TEXT
);

-- ---------------------------------------------------------------------------
-- Données de référence
-- ---------------------------------------------------------------------------
INSERT INTO source (source_id, code, nature, nom, priorite_cours) VALUES
    (1, 'eodhd',     'Service web REST',  'API EODHD',                        2),
    (2, 'fred',      'Fichier de données', 'CSV FRED',                        NULL),
    (3, 'bce',       'Fichier de données', 'CSV BCE',                         NULL),
    (4, 'wikipedia', 'Scraping',          'Wikipedia, compositions d''indices', NULL),
    (5, 'dolthub',   'Base de données',   'DoltHub post-no-preference/stocks', 1),
    (6, 'gdelt',     'Système big data',  'GDELT 2.0 sur BigQuery',           NULL)
ON CONFLICT (source_id) DO NOTHING;

INSERT INTO marche (marche_id, code, libelle) VALUES
    (1, 'US',      'États-Unis'),
    (2, 'FR_EU',   'France et zone euro'),
    (3, 'ENERGIE', 'Énergie')
ON CONFLICT (marche_id) DO NOTHING;

INSERT INTO pays (code_fips, code_iso, nom, zone_euro) VALUES
    ('US', 'US', 'États-Unis', FALSE),
    ('FR', 'FR', 'France',     TRUE),
    ('GM', 'DE', 'Allemagne',  TRUE),
    ('IT', 'IT', 'Italie',     TRUE),
    ('SP', 'ES', 'Espagne',    TRUE),
    ('NL', 'NL', 'Pays-Bas',   TRUE),
    ('BE', 'BE', 'Belgique',   TRUE),
    ('FI', 'FI', 'Finlande',   TRUE)
ON CONFLICT (code_fips) DO NOTHING;

INSERT INTO secteur (secteur_id, libelle) VALUES
    (1, 'Communication Services'), (2, 'Consumer Discretionary'), (3, 'Consumer Staples'),
    (4, 'Energy'), (5, 'Financials'), (6, 'Health Care'), (7, 'Industrials'),
    (8, 'Information Technology'), (9, 'Materials'), (10, 'Real Estate'), (11, 'Utilities')
ON CONFLICT (secteur_id) DO NOTHING;

INSERT INTO indice (indice_id, code, nom) VALUES
    (1, 'SP500',  'S&P 500'),
    (2, 'CAC40',  'CAC 40'),
    (3, 'ESTX50', 'Euro Stoxx 50')
ON CONFLICT (indice_id) DO NOTHING;

INSERT INTO indicateur
    (indicateur_id, code, libelle, unite, frequence, zone, source_id, delai_publication_jours)
VALUES
    (1, 'vix',           'Indice de volatilité VIX',              'points',    'quotidienne', 'US',         2, 1),
    (2, 'petrole_wti',   'Pétrole WTI',                           'USD/baril', 'quotidienne', 'Monde',      2, 7),
    (3, 'petrole_brent', 'Pétrole Brent',                         'USD/baril', 'quotidienne', 'Monde',      2, 7),
    (4, 'gaz_henry_hub', 'Gaz naturel Henry Hub',                 'USD/MMBtu', 'quotidienne', 'US',         2, 7),
    (5, 'gaz_europe',    'Gaz naturel Europe',                    'USD/MMBtu', 'mensuelle',   'Zone euro',  2, 50),
    (6, 'taux_fed',      'Taux effectif des fonds fédéraux',      '%',         'quotidienne', 'US',         2, 1),
    (7, 'taux_bce',      'Taux de la facilité de dépôt de la BCE', '%',        'quotidienne', 'Zone euro',  2, 1),
    (8, 'inflation_zone_euro', 'Inflation HICP, variation annuelle', '%',      'mensuelle',   'Zone euro',  3, 50)
ON CONFLICT (indicateur_id) DO NOTHING;

-- ---------------------------------------------------------------------------
-- Vues
-- ---------------------------------------------------------------------------

-- Une seule ligne par actif et par jour : celle de la source prioritaire.
CREATE OR REPLACE VIEW v_cours_consolide AS
SELECT DISTINCT ON (c.actif_id, c.date_cours)
       c.actif_id, c.date_cours, c.source_id, c.ouverture, c.haut, c.bas, c.cloture,
       c.cloture_ajustee, c.volume_ajuste
FROM cours_quotidien c
JOIN source s USING (source_id)
WHERE c.cloture_ajustee IS NOT NULL
ORDER BY c.actif_id, c.date_cours, s.priorite_cours;

-- Contrôle qualité : écart entre deux sources sur le même actif et le même jour.
CREATE OR REPLACE VIEW v_ecart_sources AS
SELECT a.ticker, c1.date_cours,
       c1.cloture AS cloture_dolthub, c2.cloture AS cloture_eodhd,
       c1.cloture_ajustee AS ajustee_dolthub, c2.cloture_ajustee AS ajustee_eodhd,
       abs(c1.cloture_ajustee / c2.cloture_ajustee - 1) AS ecart_relatif
FROM cours_quotidien c1
JOIN cours_quotidien c2 USING (actif_id, date_cours)
JOIN actif a USING (actif_id)
WHERE c1.source_id = 5 AND c2.source_id = 1;

-- Table finale pour le modèle : une ligne par actif et par jour, les 5 sources réunies.
-- Macro : dernière valeur déjà publiée à la date du cours.
-- Sentiment : veille du cours, car la journée en cours n'est pas terminée à la clôture.
CREATE MATERIALIZED VIEW IF NOT EXISTS dataset_quotidien AS
WITH dates AS (
    SELECT DISTINCT date_cours FROM cours_quotidien
),
macro AS (
    SELECT d.date_cours, i.code, o.valeur
    FROM dates d
    CROSS JOIN indicateur i
    CROSS JOIN LATERAL (
        SELECT valeur
        FROM observation_indicateur oi
        WHERE oi.indicateur_id = i.indicateur_id
          AND oi.date_observation <= d.date_cours - i.delai_publication_jours
        ORDER BY oi.date_observation DESC
        LIMIT 1
    ) o
),
macro_jour AS (
    SELECT date_cours,
           MAX(valeur) FILTER (WHERE code = 'vix')                 AS vix,
           MAX(valeur) FILTER (WHERE code = 'petrole_wti')         AS petrole_wti,
           MAX(valeur) FILTER (WHERE code = 'petrole_brent')       AS petrole_brent,
           MAX(valeur) FILTER (WHERE code = 'gaz_henry_hub')       AS gaz_henry_hub,
           MAX(valeur) FILTER (WHERE code = 'gaz_europe')          AS gaz_europe,
           MAX(valeur) FILTER (WHERE code = 'taux_fed')            AS taux_fed,
           MAX(valeur) FILTER (WHERE code = 'taux_bce')            AS taux_bce,
           MAX(valeur) FILTER (WHERE code = 'inflation_zone_euro') AS inflation_zone_euro
    FROM macro
    GROUP BY date_cours
)
SELECT c.actif_id, a.ticker, m.code AS marche, sc.libelle AS secteur, a.code_pays,
       c.date_cours, c.ouverture, c.haut, c.bas, c.cloture, c.cloture_ajustee,
       c.volume_ajuste, c.source_id,
       mj.vix, mj.petrole_wti, mj.petrole_brent, mj.gaz_henry_hub, mj.gaz_europe,
       mj.taux_fed, mj.taux_bce, mj.inflation_zone_euro,
       s.ton_moyen, s.goldstein_moyen, s.nb_mentions
FROM v_cours_consolide c
JOIN actif a USING (actif_id)
JOIN marche m USING (marche_id)
LEFT JOIN secteur sc USING (secteur_id)
LEFT JOIN macro_jour mj USING (date_cours)
LEFT JOIN sentiment_quotidien s
       ON s.code_pays = a.code_pays AND s.date_sentiment = c.date_cours - 1
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS idx_dataset_actif_date ON dataset_quotidien (actif_id, date_cours);
CREATE INDEX IF NOT EXISTS idx_dataset_marche_date ON dataset_quotidien (marche, date_cours);
