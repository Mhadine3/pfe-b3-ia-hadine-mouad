"""La chaîne d'agrégation : une étape = une fonction = un fichier intermédiaire.

    01 BRUT      copie des derniers fichiers de data/raw, jamais modifiés
    02 NETTOYÉ   par source : entrées corrompues, doublons exacts, valeurs
                 manquantes, valeurs hors domaine, bougies incohérentes
    03 HOMOGÈNE  formats communs : noms de colonnes, dates ISO 8601, types et
                 précisions, libellés (indices, tickers, secteurs, pays), doublons de clé
    04 AGRÉGÉ    périmètre (--depuis) et liens entre sources : ticker -> univers
                 d'actifs, série -> indicateur, pays FIPS -> ISO
    05 FINAL     une table par cible de la base, prête à importer

Chaque exécution écrit ses fichiers dans data/etapes/<run_id>/ :
    01_brut/<source>/...  02_nettoye/<source>.csv  03_homogene/<source>.csv
    04_agrege/<source>.csv  05_final/<table>.csv
    rejets/<source>.csv   lignes rejetées, avec la règle et le motif (isolées pour analyse)
    impacts.csv, impacts.md   chiffres d'impact de chaque règle (journal des règles)
"""
from __future__ import annotations

import csv
import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from . import referentiels as ref
from . import regles as R
from .regles import Domaine

log = logging.getLogger("agregation")

# Nom du fichier brut de chaque source (format des données brutes, docs/backlog.md)
FICHIER_BRUT = {
    "wikipedia": "composition",
    "fred": None,  # un fichier par série : fred/<horodatage>_<SERIE>.csv
    "bce": "hicp",
    "dolthub": "ohlcv",
    "eodhd": "eod",
    "gdelt": "sentiment",
}
NOM_BRUT = re.compile(r"^(\d{8}T\d{6})_(.+)\.csv$")  # <AAAAMMJJTHHMMSS>_<nom>.csv

PHASES = {
    "01_brut": "01 brut",
    "02_nettoye": "02 nettoyé",
    "03_homogene": "03 homogène",
    "04_agrege": "04 agrégé",
    "05_final": "05 final",
}

COLONNES_COURS = ["ticker", "jour", "ouverture", "plus_haut", "plus_bas", "cloture",
                  "cloture_ajustee", "volume"]


class DonneesAbsentes(Exception):
    """Aucun fichier brut pour une source : l'extraction n'a pas tourné."""


@dataclass
class Sortie:
    """Résultat de la chaîne pour une source : les tables finales à importer."""

    source: str
    fichiers: list[Path]
    lignes_lues: int
    tables: dict[str, pd.DataFrame]
    jour_fichier: date


@dataclass
class Contexte:
    """Informations partagées entre sources : l'univers d'actifs connu."""

    tickers_connus: set[str] = field(default_factory=set)


class Chaine:
    """Applique les règles, écrit les fichiers intermédiaires, collecte les impacts."""

    def __init__(self, run_id: str, dossier_raw: Path, dossier_etapes: Path,
                 depuis: date, aujourdhui: date | None = None):
        self.run_id = run_id
        self.dossier_raw = Path(dossier_raw)
        self.dossier = Path(dossier_etapes) / run_id
        self.depuis = depuis
        self.aujourdhui = aujourdhui or date.today()
        self.impacts: list[dict] = []
        self.rejets: dict[str, list[pd.DataFrame]] = {}

    # --- enregistrement des règles -----------------------------------------
    def appliquer(self, source: str, phase: str, resultat: tuple[pd.DataFrame, R.Impact]) -> pd.DataFrame:
        df, impact = resultat
        self.impacts.append({
            "run_id": self.run_id, "source": source, "phase": PHASES[phase],
            "regle": impact.regle, "fonction": impact.fonction, "motif": impact.motif or "",
            "lignes_avant": impact.avant, "lignes_apres": impact.apres,
            "lignes_rejetees": impact.lignes_rejetees if impact.motif else max(impact.avant - impact.apres, 0),
            "valeurs_modifiees": impact.valeurs_modifiees, "detail": impact.detail,
        })
        if impact.motif and impact.rejets is not None and len(impact.rejets):
            rejets = impact.rejets.copy()
            rejets.insert(0, "phase", PHASES[phase])
            self.rejets.setdefault(source, []).append(rejets)
            log.info("  %s %s %-28s %5d -> %5d  (%d rejetée(s) %s)", source, impact.regle,
                     impact.fonction, impact.avant, impact.apres, impact.lignes_rejetees, impact.motif)
        else:
            log.debug("  %s %s %s %d -> %d", source, impact.regle, impact.fonction, impact.avant, impact.apres)
        return df

    def rejets_par_motif(self, source: str) -> dict[str, int]:
        """Lignes rejetées par motif pour une source (écrites dans rejet_chargement)."""
        total: dict[str, int] = {}
        for i in self.impacts:
            if i["source"] == source and i["motif"] and i["lignes_rejetees"]:
                total[i["motif"]] = total.get(i["motif"], 0) + i["lignes_rejetees"]
        return total

    # --- fichiers ------------------------------------------------------------
    def ecrire(self, phase: str, nom: str, df: pd.DataFrame) -> Path:
        chemin = self.dossier / phase / f"{nom}.csv"
        chemin.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(chemin, index=False, encoding="utf-8")
        return chemin

    def ecrire_impacts(self) -> tuple[Path, Path]:
        """impacts.csv, impacts.md et rejets/<source>.csv de l'exécution."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        impacts = pd.DataFrame(self.impacts, columns=[
            "run_id", "source", "phase", "regle", "fonction", "motif", "lignes_avant",
            "lignes_apres", "lignes_rejetees", "valeurs_modifiees", "detail"])
        chemin_csv = self.dossier / "impacts.csv"
        impacts.to_csv(chemin_csv, index=False, encoding="utf-8")

        for source, morceaux in self.rejets.items():
            rejets = pd.concat(morceaux, ignore_index=True)
            debut = ["phase", "regle", "motif", "_fichier", "_ligne"]
            rejets = rejets[[c for c in debut if c in rejets] + [c for c in rejets if c not in debut]]
            chemin = self.dossier / "rejets" / f"{source}.csv"
            chemin.parent.mkdir(parents=True, exist_ok=True)
            rejets.to_csv(chemin, index=False, encoding="utf-8")

        chemin_md = self.dossier / "impacts.md"
        chemin_md.write_text(impacts_en_markdown(impacts, self.run_id), encoding="utf-8")
        return chemin_csv, chemin_md


def impacts_en_markdown(impacts: pd.DataFrame, run_id: str) -> str:
    lignes = [f"# Impacts des règles de nettoyage, exécution {run_id}", "",
              "Produit par `aggregate.py`. Règles décrites dans `docs/regles_nettoyage.md`.", ""]
    for source, groupe in impacts.groupby("source", sort=False):
        rejetees = int(groupe.loc[groupe["motif"] != "", "lignes_rejetees"].sum())
        lignes += [f"## {source}", "",
                   f"Lignes lues : {int(groupe['lignes_avant'].iloc[0])}, "
                   f"rejetées : {rejetees}, en sortie de la dernière règle : "
                   f"{int(groupe['lignes_apres'].iloc[-1])}", "",
                   "| Étape | Règle | Fonction | Motif | Avant | Après | Rejetées | Valeurs modifiées | Détail |",
                   "|---|---|---|---|---:|---:|---:|---:|---|"]
        for _, i in groupe.iterrows():
            detail = str(i["detail"]).replace("|", "/")
            lignes.append(f"| {i['phase']} | {i['regle']} | `{i['fonction']}` | {i['motif'] or '-'} | "
                          f"{i['lignes_avant']} | {i['lignes_apres']} | {i['lignes_rejetees']} | "
                          f"{i['valeurs_modifiees']} | {detail} |")
        lignes.append("")
    return "\n".join(lignes)


# =============================================================================
# Lecture des fichiers bruts
# =============================================================================
def derniers_fichiers(dossier_raw: Path, source: str) -> list[Path]:
    """Le dernier fichier brut de la source (pour FRED : le dernier de chaque série).

    Les noms commencent par l'horodatage AAAAMMJJTHHMMSS : l'ordre alphabétique
    est l'ordre chronologique.
    """
    dossier = Path(dossier_raw) / source
    par_nom: dict[str, Path] = {}
    for chemin in sorted(dossier.glob("*.csv")) if dossier.exists() else []:
        m = NOM_BRUT.match(chemin.name)
        if not m:
            continue
        nom = m.group(2)
        if FICHIER_BRUT[source] is None or nom == FICHIER_BRUT[source]:
            par_nom[nom] = chemin  # le plus récent écrase les précédents
    if not par_nom:
        # nom court du dossier : jamais de chemin absolu (/home/<nom>) dans le journal ni la base
        raise DonneesAbsentes(f"aucun fichier brut dans {Path(dossier_raw).name}/{source} : "
                              "lancer d'abord extract.py")
    return [par_nom[n] for n in sorted(par_nom)]


def date_du_fichier(chemin: Path) -> date:
    """Date de collecte lue dans le nom du fichier brut (20261116T080000_... -> 2026-11-16)."""
    return datetime.strptime(NOM_BRUT.match(chemin.name).group(1)[:8], "%Y%m%d").date()


def lire_csv_brut(chemin: Path) -> tuple[pd.DataFrame, int]:
    """Lit un CSV brut en texte, sans rien interpréter, et note pour chaque ligne :
    _fichier, _ligne (numéro dans le fichier) et _nb_champs (champs lus).

    Une ligne tronquée est complétée par des cases vides : c'est R01 qui la
    rejettera, grâce à _nb_champs. Un octet non UTF-8 devient « � » (repéré par R01).
    """
    lignes = []
    with open(chemin, encoding="utf-8-sig", errors="replace", newline="") as f:
        lecteur = csv.reader(f)
        entete = [c.strip() for c in next(lecteur, [])]
        for numero, champs in enumerate(lecteur, start=2):
            if not any(c.strip() for c in champs):
                continue  # ligne vide
            ligne = {"_fichier": chemin.name, "_ligne": numero, "_nb_champs": len(champs)}
            for i, col in enumerate(entete):
                ligne[col] = champs[i] if i < len(champs) else None
            lignes.append(ligne)
    colonnes = ["_fichier", "_ligne", "_nb_champs", *entete]
    return pd.DataFrame(lignes, columns=colonnes, dtype=object), len(entete)


# =============================================================================
# 01 BRUT
# =============================================================================
def etape_01_brut(chaine: Chaine, source: str) -> tuple[pd.DataFrame, int, list[Path]]:
    """Copie les derniers fichiers bruts dans 01_brut/<source>/ et les lit en texte."""
    fichiers = derniers_fichiers(chaine.dossier_raw, source)
    copie = chaine.dossier / "01_brut" / source
    copie.mkdir(parents=True, exist_ok=True)
    morceaux, nb_colonnes = [], 0
    for chemin in fichiers:
        shutil.copy2(chemin, copie / chemin.name)
        df, nb_colonnes = lire_csv_brut(chemin)
        if source == "fred":
            # Un fichier par série, colonnes (date, <SERIE>) : mis bout à bout en
            # format long (serie, date, valeur) pour appliquer les mêmes règles.
            serie = NOM_BRUT.match(chemin.name).group(2)
            colonnes = [c for c in df.columns if not c.startswith("_")]
            if serie not in colonnes or len(colonnes) != 2:
                raise ValueError(f"{chemin.name} : colonnes {colonnes}, attendu (date, {serie})")
            col_date = colonnes[0] if colonnes[1] == serie else colonnes[1]  # observation_date ou DATE
            df = df.rename(columns={col_date: "date", serie: "valeur"})
            df.insert(3, "serie", serie)
        if source == "bce":
            df.insert(3, "serie", "hicp")
        morceaux.append(df)
    brut = pd.concat(morceaux, ignore_index=True)
    log.info("%s : %d ligne(s) lue(s) dans %s", source, len(brut), ", ".join(p.name for p in fichiers))
    return brut, nb_colonnes, fichiers


# =============================================================================
# 02 NETTOYÉ
# =============================================================================
PRIX = Domaine(min=0, min_exclu=True)
POSITIF = Domaine(min=0)


def etape_02_nettoyer(chaine: Chaine, source: str, df: pd.DataFrame, nb_colonnes: int) -> pd.DataFrame:
    """Par source : entrées corrompues, doublons exacts, nombres, manquants, domaines."""
    a = lambda resultat: chaine.appliquer(source, "02_nettoye", resultat)  # noqa: E731

    df = a(R.supprimer_lignes_corrompues(df, nb_colonnes))
    df = a(R.supprimer_doublons_exacts(df))

    if source == "wikipedia":
        df = a(R.traiter_valeurs_manquantes(df, ["indice", "ticker", "entreprise"], ["secteur"]))

    elif source == "fred":
        df = a(R.convertir_nombres(df, ["valeur"]))
        df = a(R.traiter_valeurs_manquantes(df, ["date", "valeur"]))

    elif source == "bce":
        df = a(R.convertir_nombres(df, ["OBS_VALUE"]))
        df = a(R.traiter_valeurs_manquantes(df, ["TIME_PERIOD", "OBS_VALUE"]))

    elif source in ("eodhd", "dolthub"):
        prix = ["open", "high", "low", "close"] + (["adjusted_close"] if source == "eodhd" else [])
        symbole = "ticker" if source == "eodhd" else "act_symbol"
        df = a(R.convertir_nombres(df, prix + ["volume"]))
        facultatives = ["adjusted_close"] if source == "eodhd" else []
        df = a(R.traiter_valeurs_manquantes(df, ["date", symbole, "open", "high", "low", "close", "volume"],
                                            facultatives))
        df = a(R.rejeter_hors_domaine(df, {**{p: PRIX for p in prix}, "volume": POSITIF}))
        df = a(R.rejeter_bougies_incoherentes(df))

    elif source == "gdelt":
        nombres = ["nb_evenements", "nb_mentions", "ton_moyen", "goldstein_moyen"]
        df = a(R.convertir_nombres(df, nombres))
        df = a(R.traiter_valeurs_manquantes(df, ["jour", "pays", "nb_evenements", "nb_mentions"],
                                            ["ton_moyen", "goldstein_moyen"]))
        df = a(R.rejeter_hors_domaine(df, {
            "nb_evenements": POSITIF, "nb_mentions": POSITIF,
            "ton_moyen": Domaine(ref.TON_MIN, ref.TON_MAX),
            "goldstein_moyen": Domaine(ref.GOLDSTEIN_MIN, ref.GOLDSTEIN_MAX)}))

    chaine.ecrire("02_nettoye", source, df)
    return df


# =============================================================================
# 03 HOMOGÈNE
# =============================================================================
def etape_03_homogeneiser(chaine: Chaine, source: str, df: pd.DataFrame) -> pd.DataFrame:
    """Formats communs : colonnes, dates ISO 8601, types, libellés ; puis doublons de clé."""
    a = lambda resultat: chaine.appliquer(source, "03_homogene", resultat)  # noqa: E731
    periode_cours = Domaine(ref.PREMIER_JOUR_COURS, chaine.aujourdhui)

    if source == "wikipedia":
        df = a(R.nettoyer_textes(df, ["entreprise"]))
        df = a(R.harmoniser_indices(df))
        df = a(R.harmoniser_tickers(df, "wikipedia"))
        df = a(R.harmoniser_secteurs(df))
        df = a(R.supprimer_doublons_cle(df, ["code_indice", "ticker"]))

    elif source in ("fred", "bce"):
        noms = {"date": "date_observation"} if source == "fred" else \
               {"TIME_PERIOD": "date_observation", "OBS_VALUE": "valeur"}
        df = a(R.renommer_colonnes(df, noms))
        df = df[["_fichier", "_ligne", "serie", "date_observation", "valeur"]]
        df = a(R.relier_indicateurs(df))
        mensuel = source == "bce"
        df = a(R.normaliser_dates(df, "date_observation", mensuel=mensuel))
        df = a(R.convertir_types(df, decimales={"valeur": ref.DECIMALES_VALEUR}))
        df = a(R.supprimer_doublons_cle(df, ["code_indicateur", "date_observation"]))

    elif source in ("eodhd", "dolthub"):
        noms = {"date": "jour", "open": "ouverture", "high": "plus_haut", "low": "plus_bas",
                "close": "cloture", "adjusted_close": "cloture_ajustee"}
        df = a(R.renommer_colonnes(df, noms))
        if source == "dolthub":
            df = df.assign(cloture_ajustee=float("nan"))  # DoltHub ne fournit pas de clôture ajustée
        df = a(R.normaliser_dates(df, "jour"))
        df = a(R.rejeter_hors_domaine(df, {"jour": periode_cours}))
        df = a(R.harmoniser_tickers(df, source, colonne="ticker" if source == "eodhd" else "act_symbol"))
        prix = ["ouverture", "plus_haut", "plus_bas", "cloture", "cloture_ajustee"]
        df = a(R.convertir_types(df, entiers=["volume"], decimales={p: ref.DECIMALES_PRIX for p in prix}))
        df = a(R.supprimer_doublons_cle(df, ["ticker", "jour"]))

    elif source == "gdelt":
        df = a(R.normaliser_dates(df, "jour"))
        df = a(R.rejeter_hors_domaine(df, {"jour": Domaine(ref.PREMIER_JOUR_GDELT, chaine.aujourdhui)}))
        df = a(R.convertir_pays_fips(df))
        df = a(R.convertir_types(df, entiers=["nb_evenements", "nb_mentions"],
                                 decimales={"ton_moyen": ref.DECIMALES_TON,
                                            "goldstein_moyen": ref.DECIMALES_GOLDSTEIN}))
        df = a(R.supprimer_doublons_cle(df, ["code_pays", "jour"]))

    chaine.ecrire("03_homogene", source, df)
    return df


# =============================================================================
# 04 AGRÉGÉ
# =============================================================================
def etape_04_agreger(chaine: Chaine, source: str, df: pd.DataFrame,
                     contexte: Contexte) -> pd.DataFrame | dict[str, pd.DataFrame]:
    """Périmètre et liens : univers d'actifs, période, indicateurs, pays."""
    a = lambda resultat: chaine.appliquer(source, "04_agrege", resultat)  # noqa: E731

    if source == "wikipedia":
        # Une ligne par appartenance (composition), puis une ligne par actif (univers)
        composition = df
        actifs = a(R.fusionner_actifs(composition))
        actifs = a(R.ajouter_etf_suivis(actifs))
        actifs = a(R.affecter_marches(actifs))
        contexte.tickers_connus |= set(actifs["ticker"])
        chaine.ecrire("04_agrege", "wikipedia_composition", composition)
        chaine.ecrire("04_agrege", "wikipedia_actifs", actifs)
        return {"composition": composition, "actifs": actifs}

    if source in ("fred", "bce"):
        df = a(R.filtrer_periode(df, "date_observation", chaine.depuis))
    elif source in ("eodhd", "dolthub"):
        df = a(R.filtrer_periode(df, "jour", chaine.depuis))
        df = a(R.relier_actifs(df, contexte.tickers_connus))
    elif source == "gdelt":
        df = a(R.filtrer_periode(df, "jour", chaine.depuis))

    chaine.ecrire("04_agrege", source, df)
    return df


# =============================================================================
# 05 FINAL
# =============================================================================
def etape_05_finaliser(chaine: Chaine, source: str, donnees) -> dict[str, pd.DataFrame]:
    """Une table par cible de la base, avec exactement ses colonnes."""
    if source == "wikipedia":
        actifs = donnees["actifs"].rename(columns={"entreprise": "nom"})
        tables = {
            "actif": actifs[["symbole", "code_place", "ticker", "nom", "type_actif",
                             "code_marche", "code_secteur"]].sort_values("ticker").reset_index(drop=True),
            "composition_indice": donnees["composition"][["code_indice", "ticker"]]
                                  .sort_values(["code_indice", "ticker"]).reset_index(drop=True),
        }
    elif source in ("fred", "bce"):
        tables = {f"observation_indicateur_{source}":
                  donnees[["code_indicateur", "date_observation", "valeur"]]
                  .sort_values(["code_indicateur", "date_observation"]).reset_index(drop=True)}
    elif source in ("eodhd", "dolthub"):
        tables = {f"cours_quotidien_{source}":
                  donnees[COLONNES_COURS].sort_values(["ticker", "jour"]).reset_index(drop=True)}
    else:  # gdelt
        tables = {"sentiment_quotidien":
                  donnees[["code_pays", "jour", "nb_evenements", "nb_mentions", "ton_moyen",
                           "goldstein_moyen"]].sort_values(["code_pays", "jour"]).reset_index(drop=True)}
    for nom, table in tables.items():
        chaine.ecrire("05_final", nom, table)
    return tables


def executer_chaine(chaine: Chaine, source: str, contexte: Contexte) -> Sortie:
    """Enchaîne les 5 étapes pour une source."""
    brut, nb_colonnes, fichiers = etape_01_brut(chaine, source)
    nettoye = etape_02_nettoyer(chaine, source, brut, nb_colonnes)
    homogene = etape_03_homogeneiser(chaine, source, nettoye)
    agrege = etape_04_agreger(chaine, source, homogene, contexte)
    tables = etape_05_finaliser(chaine, source, agrege)
    return Sortie(source, fichiers, len(brut), tables, max(date_du_fichier(p) for p in fichiers))
