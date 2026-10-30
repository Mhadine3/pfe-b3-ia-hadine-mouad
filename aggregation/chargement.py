"""Écriture dans PostgreSQL : schéma, journal des chargements, insertions idempotentes.

Toutes les insertions passent par ON CONFLICT : relancer une étape ne crée aucun doublon.
"""
import json
import re
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import psycopg

from sources.common import env

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


def connecter() -> psycopg.Connection:
    url = env("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL absent : le renseigner dans .env (voir .env.example).")
    return psycopg.connect(url, autocommit=True)


def appliquer_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA.read_text(encoding="utf-8"))


def masquer(texte: str) -> str:
    """Retire la clé d'API des messages : ils sont affichés et enregistrés en base."""
    return re.sub(r"api_token=[^&\s'\")]+", "api_token=***", texte)


@dataclass
class Bilan:
    lus: int = 0
    rejetes: int = 0
    ecrits: int = 0
    rejets: Counter = field(default_factory=Counter)
    statut: str = "ok"
    message: str | None = None

    def ajouter_rejets(self, rejets: Counter) -> None:
        self.rejets.update(rejets)
        self.rejetes = sum(self.rejets.values())


@contextmanager
def journal(conn: psycopg.Connection, etape: str, source: str | None = None):
    """Enregistre le déroulé d'une étape. Une étape en échec ne bloque pas les suivantes."""
    bilan = Bilan()
    debut = datetime.now(timezone.utc)
    print(f"\n[{etape}]")
    try:
        yield bilan
    except Exception as e:
        bilan.statut = "echec"
        bilan.message = masquer(f"{type(e).__name__}: {e}")[:1000]
    conn.execute(
        """
        INSERT INTO execution_chargement
            (etape, source_id, debut, fin, statut, nb_lus, nb_rejetes, nb_ecrits, rejets, message)
        VALUES (%s, (SELECT source_id FROM source WHERE code = %s), %s, now(), %s, %s, %s, %s, %s, %s)
        """,
        (etape, source, debut, bilan.statut, bilan.lus, bilan.rejetes, bilan.ecrits,
         json.dumps(bilan.rejets, ensure_ascii=False), bilan.message),
    )
    print(f"   {bilan.statut} : {bilan.lus:,} lus, {bilan.rejetes:,} rejetés, {bilan.ecrits:,} écrits")
    if bilan.rejets:
        print(f"   rejets : {dict(bilan.rejets)}")
    if bilan.message:
        print(f"   {bilan.message}")


def _lignes(df: pd.DataFrame, colonnes: list[str]) -> list[tuple]:
    """Convertit un DataFrame en lignes Python : NaN -> None, Timestamp -> date."""
    extrait = df[colonnes].copy()
    for col in colonnes:
        if pd.api.types.is_datetime64_any_dtype(extrait[col]):
            extrait[col] = extrait[col].dt.date
    objets = extrait.astype(object)
    return [tuple(l) for l in objets.where(objets.notna(), None).to_numpy().tolist()]


def _ecrire(conn: psycopg.Connection, sql: str, lignes: list[tuple]) -> int:
    if lignes:
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(sql, lignes)
    return len(lignes)


def charger_univers(
    conn: psycopg.Connection, actifs: pd.DataFrame, compositions: pd.DataFrame, jour: date
) -> int:
    with conn.transaction():
        ecrits = _ecrire(
            conn,
            """
            INSERT INTO actif (ticker, symbole_dolthub, nom, type_actif, bourse, devise,
                               code_pays, secteur_id, marche_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s,
                    (SELECT secteur_id FROM secteur WHERE libelle = %s),
                    (SELECT marche_id FROM marche WHERE code = %s))
            ON CONFLICT (ticker) DO UPDATE SET
                nom = EXCLUDED.nom,
                secteur_id = COALESCE(EXCLUDED.secteur_id, actif.secteur_id),
                marche_id = EXCLUDED.marche_id
            """,
            _lignes(actifs, ["ticker", "symbole_dolthub", "nom", "type_actif", "bourse", "devise",
                             "code_pays", "secteur", "marche"]),
        )
        _ecrire(
            conn,
            """
            INSERT INTO composition_indice (indice_id, actif_id, premiere_observation, derniere_observation)
            SELECT i.indice_id, a.actif_id, %(jour)s, %(jour)s
            FROM indice i, actif a
            WHERE i.code = %(indice)s AND a.ticker = %(ticker)s
            ON CONFLICT (indice_id, actif_id)
            DO UPDATE SET derniere_observation = EXCLUDED.derniere_observation
            """,
            [{"jour": jour, "indice": i, "ticker": t}
             for i, t in _lignes(compositions, ["indice", "ticker"])],
        )
    return ecrits


def charger_observations(conn: psycopg.Connection, df: pd.DataFrame) -> int:
    return _ecrire(
        conn,
        """
        INSERT INTO observation_indicateur (indicateur_id, date_observation, valeur)
        VALUES ((SELECT indicateur_id FROM indicateur WHERE code = %s), %s, %s)
        ON CONFLICT (indicateur_id, date_observation) DO UPDATE SET valeur = EXCLUDED.valeur
        """,
        _lignes(df, ["indicateur", "date", "valeur"]),
    )


def charger_sentiment(conn: psycopg.Connection, df: pd.DataFrame) -> int:
    return _ecrire(
        conn,
        """
        INSERT INTO sentiment_quotidien
            (code_pays, date_sentiment, nb_evenements, nb_mentions, ton_moyen, goldstein_moyen)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (code_pays, date_sentiment) DO UPDATE SET
            nb_evenements = EXCLUDED.nb_evenements,
            nb_mentions = EXCLUDED.nb_mentions,
            ton_moyen = EXCLUDED.ton_moyen,
            goldstein_moyen = EXCLUDED.goldstein_moyen
        """,
        _lignes(df, ["code_pays", "date_sentiment", "nb_evenements", "nb_mentions",
                     "ton_moyen", "goldstein_moyen"]),
    )


def charger_cours(conn: psycopg.Connection, df: pd.DataFrame, source: str) -> int:
    """df : ticker, date, ouverture, haut, bas, cloture, cloture_ajustee, volume, volume_ajuste."""
    return _ecrire(
        conn,
        f"""
        INSERT INTO cours_quotidien
            (actif_id, date_cours, source_id, ouverture, haut, bas, cloture,
             cloture_ajustee, volume, volume_ajuste)
        VALUES ((SELECT actif_id FROM actif WHERE ticker = %s), %s,
                (SELECT source_id FROM source WHERE code = '{source}'),
                %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (actif_id, date_cours, source_id) DO UPDATE SET
            ouverture = EXCLUDED.ouverture,
            haut = EXCLUDED.haut,
            bas = EXCLUDED.bas,
            cloture = EXCLUDED.cloture,
            cloture_ajustee = EXCLUDED.cloture_ajustee,
            volume = EXCLUDED.volume,
            volume_ajuste = EXCLUDED.volume_ajuste
        """,
        _lignes(df, ["ticker", "date", "ouverture", "haut", "bas", "cloture",
                     "cloture_ajustee", "volume", "volume_ajuste"]),
    )


def charger_evenements(conn: psycopg.Connection, df: pd.DataFrame) -> int:
    """df : symbole, date, type, valeur. Les évènements restent ceux de DoltHub."""
    return _ecrire(
        conn,
        """
        INSERT INTO evenement_titre (actif_id, date_effet, type_evenement, valeur, source_id)
        VALUES ((SELECT actif_id FROM actif WHERE symbole_dolthub = %s), %s, %s, %s,
                (SELECT source_id FROM source WHERE code = 'dolthub'))
        ON CONFLICT (actif_id, date_effet, type_evenement)
        DO UPDATE SET valeur = EXCLUDED.valeur
        """,
        _lignes(df, ["symbole", "date", "type", "valeur"]),
    )


def lire(conn: psycopg.Connection, sql: str, params: tuple = ()) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])


def mettre_a_jour_ajustements(conn: psycopg.Connection, df: pd.DataFrame) -> int:
    """df : actif_id, date, cloture_ajustee, volume_ajuste (cours DoltHub)."""
    return _ecrire(
        conn,
        """
        UPDATE cours_quotidien
        SET cloture_ajustee = %s, volume_ajuste = %s
        WHERE actif_id = %s AND date_cours = %s
          AND source_id = (SELECT source_id FROM source WHERE code = 'dolthub')
        """,
        _lignes(df, ["cloture_ajustee", "volume_ajuste", "actif_id", "date"]),
    )
