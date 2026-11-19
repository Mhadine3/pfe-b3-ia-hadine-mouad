"""Écriture dans PostgreSQL : import idempotent et journal des chargements.

Principe de chaque import (une transaction par source) :
  1. COPY des lignes finales dans une table temporaire (rapide, sans contrainte) ;
  2. une seule requête INSERT ... SELECT ... ON CONFLICT (clé naturelle) ;
  3. RETURNING (xmax = 0) distingue les lignes insérées des lignes mises à jour ;
     les lignes ni insérées ni mises à jour étaient déjà présentes, à l'identique.

Relancer l'import avec les mêmes fichiers n'ajoute donc aucune ligne : les
contraintes UNIQUE de db/schema.sql décident de ce qui est un doublon.

Choix DO NOTHING / DO UPDATE :
  - composition_indice : DO NOTHING. Une appartenance en cours existe ou non ;
    sa date de début ne doit pas changer à chaque relance.
  - actif, cours_quotidien, observation_indicateur, sentiment_quotidien :
    DO UPDATE ... WHERE les valeurs diffèrent. La source fait foi pour la
    dernière valeur publiée : EODHD recalcule la clôture ajustée après chaque
    dividende, FRED et la BCE révisent leurs séries, GDELT complète le dernier
    jour au fil de la journée. Une ligne identique n'est pas réécrite.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

log = logging.getLogger("agregation")


@dataclass
class Bilan:
    """Résultat d'un import : ce qui a été écrit, ce qui était déjà là."""

    inserees: int = 0
    mises_a_jour: int = 0
    deja_presentes: int = 0
    non_reliees: int = 0      # ticker absent de la table actif (motif ACTIF_INCONNU)
    detail: str = ""

    @property
    def ecrites(self) -> int:
        return self.inserees + self.mises_a_jour

    def __iadd__(self, autre: "Bilan") -> "Bilan":
        self.inserees += autre.inserees
        self.mises_a_jour += autre.mises_a_jour
        self.deja_presentes += autre.deja_presentes
        self.non_reliees += autre.non_reliees
        return self


# =============================================================================
# Schéma et connexion
# =============================================================================
def appliquer_schema(conn, chemin: Path) -> None:
    """Exécute db/schema.sql (rejouable : IF NOT EXISTS, ON CONFLICT DO NOTHING)."""
    conn.execute(Path(chemin).read_text(encoding="utf-8"))
    conn.commit()


def tickers_connus(conn) -> set[str]:
    return {t for (t,) in conn.execute("SELECT ticker FROM actif").fetchall()}


# =============================================================================
# Journal des chargements : execution_chargement et rejet_chargement
# =============================================================================
def ouvrir_execution(conn, etape: str, code_source: str | None, fichiers: str | None) -> int:
    """Crée la ligne EN_COURS, validée tout de suite : elle reste même si l'import échoue."""
    (id_execution,) = conn.execute(
        "INSERT INTO execution_chargement (etape, code_source, fichier_brut) "
        "VALUES (%s, %s, %s) RETURNING id_execution",
        (etape, code_source, fichiers)).fetchone()
    conn.commit()
    return id_execution


def terminer_execution(conn, id_execution: int, statut: str, lignes_lues: int = 0,
                       bilan: Bilan | None = None, rejets: dict[str, int] | None = None,
                       message: str | None = None) -> None:
    bilan = bilan or Bilan()
    conn.execute(
        "UPDATE execution_chargement SET fin = now(), statut = %s, lignes_lues = %s, "
        "lignes_ecrites = %s, lignes_deja_presentes = %s, message = %s WHERE id_execution = %s",
        (statut, lignes_lues, bilan.ecrites, bilan.deja_presentes, message, id_execution))
    for motif, nb in (rejets or {}).items():
        if nb > 0:
            conn.execute(
                "INSERT INTO rejet_chargement (id_execution, code_motif, nb_lignes) VALUES (%s, %s, %s) "
                "ON CONFLICT (id_execution, code_motif) DO UPDATE SET nb_lignes = EXCLUDED.nb_lignes",
                (id_execution, motif, nb))
    conn.commit()


# =============================================================================
# Outils
# =============================================================================
def _valeur(v):
    """Valeur Python pour COPY : NaN / NA -> NULL, entiers numpy -> int."""
    if v is None or v is pd.NA or (isinstance(v, float) and math.isnan(v)):
        return None
    if hasattr(v, "item"):  # numpy.int64, numpy.float64
        return v.item()
    return v


def copier_dans_temporaire(cur, table: str, colonnes: dict[str, str], df: pd.DataFrame) -> None:
    """Crée une table temporaire (supprimée à la fin de la transaction) et y copie df."""
    definition = ", ".join(f"{c} {t}" for c, t in colonnes.items())
    cur.execute(f"CREATE TEMP TABLE {table} ({definition}) ON COMMIT DROP")
    with cur.copy(f"COPY {table} ({', '.join(colonnes)}) FROM STDIN") as copie:
        for ligne in df[list(colonnes)].itertuples(index=False, name=None):
            copie.write_row([_valeur(v) for v in ligne])


def _compter(cur, total: int) -> Bilan:
    """Lit le RETURNING (xmax = 0) : True = insérée, False = mise à jour."""
    retours = [insere for (insere,) in cur.fetchall()]
    inserees = sum(1 for r in retours if r)
    return Bilan(inserees=inserees, mises_a_jour=len(retours) - inserees,
                 deja_presentes=total - len(retours))


def _non_reliees(cur, table_tmp: str) -> int:
    (n,) = cur.execute(f"SELECT count(*) FROM {table_tmp} t "
                       "WHERE NOT EXISTS (SELECT 1 FROM actif a WHERE a.ticker = t.ticker)").fetchone()
    return n


# =============================================================================
# Imports
# =============================================================================
def charger_univers(conn, actifs: pd.DataFrame, composition: pd.DataFrame, jour: date) -> Bilan:
    """Actifs (upsert) puis composition des indices historisée (RG8).

    Une appartenance absente du dernier scraping est close (date_fin) et non
    supprimée : l'historique évite le biais du survivant. `jour` est la date
    de collecte du fichier Wikipedia, utilisée comme date de début ou de fin.
    """
    with conn.transaction(), conn.cursor() as cur:
        copier_dans_temporaire(cur, "tmp_actif", {
            "symbole": "text", "code_place": "text", "nom": "text", "type_actif": "text",
            "code_marche": "text", "code_secteur": "smallint"}, actifs)
        cur.execute("""
            INSERT INTO actif (symbole, code_place, nom, type_actif, code_marche, code_secteur)
            SELECT symbole, code_place, nom, type_actif, code_marche, code_secteur FROM tmp_actif
            ON CONFLICT (symbole, code_place) DO UPDATE
               SET nom = EXCLUDED.nom, type_actif = EXCLUDED.type_actif,
                   code_marche = EXCLUDED.code_marche, code_secteur = EXCLUDED.code_secteur
             WHERE (actif.nom, actif.type_actif, actif.code_marche, actif.code_secteur)
                   IS DISTINCT FROM
                   (EXCLUDED.nom, EXCLUDED.type_actif, EXCLUDED.code_marche, EXCLUDED.code_secteur)
            RETURNING (xmax = 0)""")
        bilan_actifs = _compter(cur, len(actifs))

        copier_dans_temporaire(cur, "tmp_compo", {"code_indice": "text", "ticker": "text"}, composition)
        # Fermeture des appartenances disparues, seulement pour les indices présents dans le fichier
        cur.execute("""
            UPDATE composition_indice c SET date_fin = %(jour)s
             WHERE c.date_fin IS NULL AND c.date_debut <= %(jour)s
               AND c.code_indice IN (SELECT DISTINCT code_indice FROM tmp_compo)
               AND NOT EXISTS (SELECT 1 FROM tmp_compo t JOIN actif a ON a.ticker = t.ticker
                                WHERE t.code_indice = c.code_indice AND a.id_actif = c.id_actif)""",
                    {"jour": jour})
        closes = cur.rowcount
        cur.execute("""
            INSERT INTO composition_indice (code_indice, id_actif, date_debut)
            SELECT t.code_indice, a.id_actif, %(jour)s
              FROM tmp_compo t JOIN actif a ON a.ticker = t.ticker
            ON CONFLICT DO NOTHING
            RETURNING true""", {"jour": jour})
        bilan_compo = _compter(cur, len(composition))
        bilan_compo.mises_a_jour = closes

    bilan = Bilan()
    bilan += bilan_actifs
    bilan += bilan_compo
    bilan.detail = (f"actifs : {bilan_actifs.inserees} insérés, {bilan_actifs.mises_a_jour} mis à jour, "
                    f"{bilan_actifs.deja_presentes} identiques ; compositions : {bilan_compo.inserees} "
                    f"ouvertes, {closes} closes, {bilan_compo.deja_presentes} déjà en cours")
    return bilan


def charger_cours(conn, cours: pd.DataFrame, code_source: str) -> Bilan:
    """Cours quotidiens d'une source : clé (id_actif, jour, code_source)."""
    with conn.transaction(), conn.cursor() as cur:
        copier_dans_temporaire(cur, "tmp_cours", {
            "ticker": "text", "jour": "date", "ouverture": "numeric", "plus_haut": "numeric",
            "plus_bas": "numeric", "cloture": "numeric", "cloture_ajustee": "numeric",
            "volume": "bigint"}, cours)
        non_reliees = _non_reliees(cur, "tmp_cours")
        cur.execute("""
            INSERT INTO cours_quotidien (id_actif, jour, code_source, ouverture, plus_haut, plus_bas,
                                         cloture, cloture_ajustee, volume)
            SELECT a.id_actif, t.jour, %(source)s, t.ouverture, t.plus_haut, t.plus_bas,
                   t.cloture, t.cloture_ajustee, t.volume
              FROM tmp_cours t JOIN actif a ON a.ticker = t.ticker
            ON CONFLICT (id_actif, jour, code_source) DO UPDATE
               SET ouverture = EXCLUDED.ouverture, plus_haut = EXCLUDED.plus_haut,
                   plus_bas = EXCLUDED.plus_bas, cloture = EXCLUDED.cloture,
                   cloture_ajustee = EXCLUDED.cloture_ajustee, volume = EXCLUDED.volume
             WHERE (cours_quotidien.ouverture, cours_quotidien.plus_haut, cours_quotidien.plus_bas,
                    cours_quotidien.cloture, cours_quotidien.cloture_ajustee, cours_quotidien.volume)
                   IS DISTINCT FROM
                   (EXCLUDED.ouverture, EXCLUDED.plus_haut, EXCLUDED.plus_bas,
                    EXCLUDED.cloture, EXCLUDED.cloture_ajustee, EXCLUDED.volume)
            RETURNING (xmax = 0)""", {"source": code_source})
        bilan = _compter(cur, len(cours) - non_reliees)
    bilan.non_reliees = non_reliees
    bilan.detail = f"{bilan.inserees} insérés, {bilan.mises_a_jour} mis à jour, {bilan.deja_presentes} identiques"
    return bilan


def charger_observations(conn, observations: pd.DataFrame) -> Bilan:
    """Observations d'indicateurs : clé (code_indicateur, date_observation).

    date_disponibilite n'est pas fournie : le déclencheur de la base la calcule (RG15).
    """
    with conn.transaction(), conn.cursor() as cur:
        copier_dans_temporaire(cur, "tmp_obs", {
            "code_indicateur": "text", "date_observation": "date", "valeur": "numeric"}, observations)
        cur.execute("""
            INSERT INTO observation_indicateur (code_indicateur, date_observation, valeur)
            SELECT code_indicateur, date_observation, valeur FROM tmp_obs
            ON CONFLICT (code_indicateur, date_observation) DO UPDATE SET valeur = EXCLUDED.valeur
             WHERE observation_indicateur.valeur IS DISTINCT FROM EXCLUDED.valeur
            RETURNING (xmax = 0)""")
        bilan = _compter(cur, len(observations))
    bilan.detail = f"{bilan.inserees} insérées, {bilan.mises_a_jour} révisées, {bilan.deja_presentes} identiques"
    return bilan


def charger_sentiment(conn, sentiment: pd.DataFrame) -> Bilan:
    """Sentiment GDELT : clé (code_pays, jour)."""
    with conn.transaction(), conn.cursor() as cur:
        copier_dans_temporaire(cur, "tmp_sentiment", {
            "code_pays": "text", "jour": "date", "nb_evenements": "integer", "nb_mentions": "bigint",
            "ton_moyen": "numeric", "goldstein_moyen": "numeric"}, sentiment)
        cur.execute("""
            INSERT INTO sentiment_quotidien (code_pays, jour, nb_evenements, nb_mentions,
                                             ton_moyen, goldstein_moyen)
            SELECT code_pays, jour, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen
              FROM tmp_sentiment
            ON CONFLICT (code_pays, jour) DO UPDATE
               SET nb_evenements = EXCLUDED.nb_evenements, nb_mentions = EXCLUDED.nb_mentions,
                   ton_moyen = EXCLUDED.ton_moyen, goldstein_moyen = EXCLUDED.goldstein_moyen
             WHERE (sentiment_quotidien.nb_evenements, sentiment_quotidien.nb_mentions,
                    sentiment_quotidien.ton_moyen, sentiment_quotidien.goldstein_moyen)
                   IS DISTINCT FROM
                   (EXCLUDED.nb_evenements, EXCLUDED.nb_mentions, EXCLUDED.ton_moyen,
                    EXCLUDED.goldstein_moyen)
            RETURNING (xmax = 0)""")
        bilan = _compter(cur, len(sentiment))
    bilan.detail = f"{bilan.inserees} insérés, {bilan.mises_a_jour} mis à jour, {bilan.deja_presentes} identiques"
    return bilan


def rafraichir_dataset(conn, export: Path | None = None) -> int:
    """Recalcule la table finale dataset_quotidien et l'exporte en CSV.

    CONCURRENTLY : l'API continue de lire l'ancienne version pendant le calcul
    (possible grâce à l'index unique uq_dataset_actif_jour).
    """
    conn.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY dataset_quotidien")
    conn.commit()
    (n,) = conn.execute("SELECT count(*) FROM dataset_quotidien").fetchone()
    if export is not None:
        export.parent.mkdir(parents=True, exist_ok=True)
        with conn.cursor() as cur, open(export, "wb") as f:
            with cur.copy("COPY (SELECT * FROM dataset_quotidien ORDER BY jour, ticker) "
                          "TO STDOUT WITH (FORMAT csv, HEADER)") as copie:
                for morceau in copie:
                    f.write(morceau)
        conn.commit()
    return n
