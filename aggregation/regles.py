"""Règles de nettoyage et d'harmonisation : une fonction pure par règle.

Chaque fonction reçoit un DataFrame et renvoie (données, Impact) :
- les données gardées (une copie, l'entrée n'est jamais modifiée) ;
- un Impact : lignes avant, après, valeurs modifiées, motif de rejet et
  lignes rejetées (isolées pour analyse, pas perdues).

Aucune fonction ne lit de fichier ni la base : elles se testent seules
(tests/test_regles.py). Les numéros R01... sont ceux du journal des règles
(docs/regles_nettoyage.md).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from . import referentiels as ref


# =============================================================================
# Outils communs
# =============================================================================
@dataclass
class Impact:
    """Ce qu'une règle a changé : la preuve chiffrée du journal des règles."""

    regle: str                       # numéro de la règle, ex. "R05"
    fonction: str                    # fonction qui l'applique
    avant: int                       # lignes en entrée
    apres: int                       # lignes en sortie
    motif: str | None = None         # code motif_rejet des lignes rejetées
    valeurs_modifiees: int = 0       # valeurs corrigées, converties ou marquées
    detail: str = ""
    rejets: pd.DataFrame | None = field(default=None, repr=False)

    @property
    def lignes_rejetees(self) -> int:
        return max(self.avant - self.apres, 0) if self.motif else 0


@dataclass
class Domaine:
    """Domaine de valeurs d'une colonne : minimum, maximum, minimum exclu ou non."""

    min: object = None
    max: object = None
    min_exclu: bool = False

    def contient(self, valeur) -> bool:
        if self.min is not None and (valeur <= self.min if self.min_exclu else valeur < self.min):
            return False
        if self.max is not None and valeur > self.max:
            return False
        return True


# Textes qui signifient « pas de valeur » selon les sources
# ("." chez FRED, "nan" quand Wikipedia a une case vide, "N/A" à la main...)
VALEURS_MANQUANTES = {"", ".", "n/a", "na", "nan", "null", "none", "#n/a"}


def est_manquant(valeur) -> bool:
    if valeur is None:
        return True
    if isinstance(valeur, float) and pd.isna(valeur):
        return True
    return str(valeur).strip().lower() in VALEURS_MANQUANTES


def separer(df: pd.DataFrame, a_rejeter: pd.Series, regle: str, fonction: str, motif: str | None,
            detail: str = "", valeurs_modifiees: int = 0,
            originales: pd.DataFrame | None = None) -> tuple[pd.DataFrame, Impact]:
    """Sépare les lignes gardées des lignes rejetées et construit l'Impact.

    originales : les lignes telles qu'elles étaient avant la règle ; c'est
    leur version qui est isolée dans les rejets (on voit « abc », pas une case vide).
    """
    a_rejeter = a_rejeter.astype(bool)
    gardees = df[~a_rejeter].reset_index(drop=True)
    rejets = (df if originales is None else originales)[a_rejeter].copy()
    if len(rejets):
        rejets["regle"] = regle
        rejets["motif"] = motif or ""
    impact = Impact(regle, fonction, len(df), len(gardees), motif, valeurs_modifiees, detail,
                    rejets.reset_index(drop=True))
    return gardees, impact


def normaliser_libelle(texte) -> str:
    """Clé de comparaison d'un libellé : minuscules, sans accents ni ponctuation.

    « Énergie », « ENERGIE » et « énergie » donnent « energie » ;
    « Oil & Gas » donne « oil and gas ».
    """
    if est_manquant(texte):
        return ""
    t = unicodedata.normalize("NFKD", str(texte))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


SYMBOLE_VALIDE = re.compile(r"^[A-Z0-9][A-Z0-9\-]{0,19}$")


def normaliser_symbole(texte) -> str | None:
    """Symbole au format de la base : majuscules, « . », « / » et espaces -> « - ».

    BRK.B (Wikipedia, DoltHub) et BRK-B (EODHD) donnent tous deux BRK-B :
    c'est ce qui permet de relier les trois sources au même actif.
    Renvoie None si le symbole reste illisible.
    """
    if est_manquant(texte):
        return None
    s = re.sub(r"[.\s/]+", "-", str(texte).strip().upper())
    return s if SYMBOLE_VALIDE.match(s) else None


def lire_nombre(texte) -> tuple[float | None, bool]:
    """(valeur, lisible). Valeur manquante -> (None, True) ; texte illisible -> (None, False).

    La virgule décimale française est acceptée (« 12,5 » -> 12.5).
    """
    if est_manquant(texte):
        return None, True
    t = str(texte).strip()
    if re.fullmatch(r"[+-]?\d+,\d+", t):
        t = t.replace(",", ".")
    try:
        valeur = float(t)
    except ValueError:
        return None, False
    if valeur != valeur or valeur in (float("inf"), float("-inf")):
        return None, False
    return valeur, True


FORMATS_DATE = [
    "%Y-%m-%d",           # ISO 8601 (EODHD, FRED, GDELT)
    "%Y-%m-%d %H:%M:%S",  # date avec heure (DoltHub)
    "%Y-%m-%dT%H:%M:%S",
    "%Y%m%d",             # format compact de GDELT (SQLDATE)
    "%d/%m/%Y",           # format français : 12/03/2026 = 12 mars
    "%Y/%m/%d",
]
FORMATS_MOIS = ["%Y-%m", "%Y-%m-%d", "%Y%m"]  # BCE : TIME_PERIOD = 2026-09


def lire_date(texte, mensuel: bool = False) -> date | None:
    """Date lue dans l'un des formats connus, ou None si impossible.

    mensuel=True : la date est ramenée au 1er du mois (convention de la base).
    Une date à barres est lue jour/mois/année (usage français), jamais mois/jour.
    """
    if est_manquant(texte):
        return None
    t = str(texte).strip()
    for fmt in (FORMATS_MOIS if mensuel else FORMATS_DATE):
        try:
            d = datetime.strptime(t, fmt).date()
        except ValueError:
            continue
        return d.replace(day=1) if mensuel else d
    return None


# =============================================================================
# 02 NETTOYÉ : entrées corrompues, doublons exacts, valeurs manquantes, domaines
# =============================================================================
def supprimer_lignes_corrompues(df: pd.DataFrame, nb_colonnes: int) -> tuple[pd.DataFrame, Impact]:
    """R01 : rejette les lignes tronquées ou trop longues et les caractères illisibles.

    Le lecteur de fichiers brut note dans _nb_champs le nombre de champs lus ;
    un caractère « � » signale un octet qui n'était pas de l'UTF-8.
    """
    mauvais_nombre = df["_nb_champs"] != nb_colonnes
    colonnes = [c for c in df.columns if not c.startswith("_")]
    illisible = df[colonnes].apply(lambda col: col.map(lambda v: "�" in str(v))).any(axis=1)
    return separer(df, mauvais_nombre | illisible, "R01", "supprimer_lignes_corrompues",
                   "LIGNE_CORROMPUE",
                   f"{int(mauvais_nombre.sum())} ligne(s) sans {nb_colonnes} champs, "
                   f"{int((illisible & ~mauvais_nombre).sum())} avec un encodage illisible")


def supprimer_doublons_exacts(df: pd.DataFrame) -> tuple[pd.DataFrame, Impact]:
    """R02 : une ligne identique, champ pour champ, à une ligne précédente est rejetée."""
    colonnes = [c for c in df.columns if not c.startswith("_")]
    doublon = df.duplicated(subset=colonnes, keep="first")
    return separer(df, doublon, "R02", "supprimer_doublons_exacts", "DOUBLON",
                   "même contenu sur toutes les colonnes, la première occurrence est gardée")


def convertir_nombres(df: pd.DataFrame, colonnes: list[str]) -> tuple[pd.DataFrame, Impact]:
    """R03 : texte -> nombre décimal ; une valeur illisible (« abc ») rend la ligne corrompue.

    Une valeur manquante (vide, « . », N/A) devient une case vide (NaN),
    traitée ensuite par R04.
    """
    out = df.copy()
    illisible = pd.Series(False, index=df.index)
    virgules = 0
    for col in colonnes:
        lus = df[col].map(lire_nombre)
        out[col] = lus.map(lambda x: x[0]).astype("float64")
        illisible |= ~lus.map(lambda x: x[1]).astype(bool)
        virgules += int(df[col].map(lambda v: bool(re.fullmatch(r"\s*[+-]?\d+,\d+\s*", str(v)))).sum())
    return separer(out, illisible, "R03", "convertir_nombres", "LIGNE_CORROMPUE",
                   f"colonnes {', '.join(colonnes)} ; {virgules} virgule(s) décimale(s) convertie(s)",
                   valeurs_modifiees=virgules, originales=df)


def traiter_valeurs_manquantes(df: pd.DataFrame, obligatoires: list[str],
                               facultatives: list[str] = ()) -> tuple[pd.DataFrame, Impact]:
    """R04 : valeur obligatoire absente -> ligne supprimée ; facultative -> marquée vide.

    On ne complète jamais un prix ou un indicateur : une valeur inventée
    deviendrait une variable du modèle de signaux. Les colonnes facultatives
    (clôture ajustée, ton GDELT, secteur) restent vides (NULL en base).
    """
    manque = df[obligatoires].apply(lambda col: col.map(est_manquant)).any(axis=1)
    marquees = 0
    if facultatives:
        marquees = int(df.loc[~manque, list(facultatives)].apply(lambda c: c.map(est_manquant)).sum().sum())
    return separer(df, manque, "R04", "traiter_valeurs_manquantes", "VALEUR_MANQUANTE",
                   f"obligatoires : {', '.join(obligatoires)} (ligne supprimée) ; "
                   f"facultatives : {', '.join(facultatives) or 'aucune'} ({marquees} valeur(s) "
                   f"marquée(s) vide(s))",
                   valeurs_modifiees=marquees)


def rejeter_hors_domaine(df: pd.DataFrame, domaines: dict[str, Domaine]) -> tuple[pd.DataFrame, Impact]:
    """R05 : rejette les lignes dont une valeur sort de son domaine (prix <= 0, ton > 100...).

    Une case vide n'est pas jugée ici (elle a été traitée par R04).
    """
    hors = pd.Series(False, index=df.index)
    for col, dom in domaines.items():
        hors |= df[col].map(lambda v: not est_manquant(v) and not dom.contient(v)).astype(bool)
    texte = ", ".join(f"{c} {_texte_domaine(d)}" for c, d in domaines.items())
    return separer(df, hors, "R05", "rejeter_hors_domaine", "HORS_DOMAINE", texte)


def _texte_domaine(d: Domaine) -> str:
    morceaux = []
    if d.min is not None:
        morceaux.append(f"{'>' if d.min_exclu else '>='} {d.min}")
    if d.max is not None:
        morceaux.append(f"<= {d.max}")
    return " et ".join(morceaux)


def rejeter_bougies_incoherentes(df: pd.DataFrame, ouverture="open", haut="high", bas="low",
                                 cloture="close") -> tuple[pd.DataFrame, Impact]:
    """R06 : rejette une bougie impossible (plus haut < plus bas, ouverture ou clôture hors bornes)."""
    o, h, b, c = df[ouverture], df[haut], df[bas], df[cloture]
    incoherente = (h < b) | (o < b) | (o > h) | (c < b) | (c > h)
    return separer(df, incoherente, "R06", "rejeter_bougies_incoherentes", "INCOHERENCE_OHLC",
                   "plus bas <= ouverture, clôture <= plus haut")


# =============================================================================
# 03 HOMOGÈNE : dates ISO 8601, types et unités, libellés, doublons de clé
# =============================================================================
def renommer_colonnes(df: pd.DataFrame, noms: dict[str, str]) -> tuple[pd.DataFrame, Impact]:
    """R07 : noms de colonnes communs à toutes les sources (ceux de la base)."""
    out = df.rename(columns=noms)
    return out, Impact("R07", "renommer_colonnes", len(df), len(out), None, 0,
                       ", ".join(f"{a} -> {b}" for a, b in noms.items() if a != b))


def normaliser_dates(df: pd.DataFrame, colonne: str, mensuel: bool = False) -> tuple[pd.DataFrame, Impact]:
    """R08 : toutes les dates au format ISO 8601 (type date) ; illisible -> rejet.

    Formats acceptés : AAAA-MM-JJ, avec ou sans heure, AAAAMMJJ, JJ/MM/AAAA.
    mensuel=True : AAAA-MM, ramené au 1er du mois.
    """
    out = df.copy()
    lues = df[colonne].map(lambda v: lire_date(v, mensuel))
    out[colonne] = lues
    invalide = lues.isna()
    deja_iso = df[colonne].astype(str).str.strip() == lues.map(lambda d: d.isoformat() if d else "")
    reformatees = int((~invalide & ~deja_iso).sum())
    return separer(out, invalide, "R08", "normaliser_dates", "DATE_INVALIDE",
                   f"colonne {colonne}{' (mensuelle, 1er du mois)' if mensuel else ''} ; "
                   f"{reformatees} date(s) réécrite(s) en ISO 8601",
                   valeurs_modifiees=reformatees, originales=df)


def convertir_types(df: pd.DataFrame, entiers: list[str] = (),
                    decimales: dict[str, int] | None = None) -> tuple[pd.DataFrame, Impact]:
    """R09 : un type et une précision par colonne, ceux de la base.

    Entiers (volumes, comptages) arrondis à l'unité ; décimaux arrondis à la
    précision de la colonne NUMERIC (6 décimales pour un prix). Compte les
    valeurs que l'arrondi a réellement changées.
    """
    out = df.copy()
    modifiees = 0
    for col in entiers:
        arrondi = out[col].round(0)
        modifiees += int((arrondi != out[col]).sum())
        out[col] = arrondi.astype("int64")
    for col, n in (decimales or {}).items():
        arrondi = out[col].round(n)
        modifiees += int(((arrondi != out[col]) & out[col].notna()).sum())
        out[col] = arrondi
    detail = ", ".join([f"{c} entier" for c in entiers] +
                       [f"{c} {n} déc." for c, n in (decimales or {}).items()])
    return out, Impact("R09", "convertir_types", len(df), len(out), None, modifiees, detail)


def nettoyer_textes(df: pd.DataFrame, colonnes: list[str],
                    longueur_max: int = ref.LONGUEUR_MAX_NOM) -> tuple[pd.DataFrame, Impact]:
    """R10 : espaces superflus retirés, longueur limitée à celle de la colonne de la base."""
    out = df.copy()
    modifiees = 0
    for col in colonnes:
        propre = df[col].map(lambda v: re.sub(r"\s+", " ", str(v)).strip()[:longueur_max])
        modifiees += int((propre != df[col]).sum())
        out[col] = propre
    return out, Impact("R10", "nettoyer_textes", len(df), len(out), None, modifiees,
                       f"colonnes {', '.join(colonnes)}, {longueur_max} caractères au plus")


def harmoniser_indices(df: pd.DataFrame, colonne: str = "indice") -> tuple[pd.DataFrame, Impact]:
    """R11 : libellé d'indice -> code de la base (S&P 500 -> SP500) ; inconnu -> hors périmètre."""
    table = {normaliser_libelle(k).replace(" ", ""): v for k, v in ref.INDICES.items()}
    out = df.copy()
    out["code_indice"] = df[colonne].map(lambda v: table.get(normaliser_libelle(v).replace(" ", "")))
    return separer(out, out["code_indice"].isna(), "R11", "harmoniser_indices", "HORS_PERIMETRE",
                   f"référentiel : {', '.join(sorted(set(ref.INDICES.values())))}")


def decouper_ticker(texte, source: str, code_indice: str | None = None) -> tuple[str | None, str | None]:
    """(symbole, code_place) d'un ticker, selon la convention de sa source.

    - eodhd     : SYMBOLE.PLACE (AAPL.US, BRK-B.US, SAP.XETRA)
    - dolthub   : symbole US sans suffixe (BRK.B)
    - wikipedia : S&P 500 sans suffixe (BRK.B) ; pages européennes avec le
                  suffixe Yahoo (TTE.PA, SAP.DE) ou sans (place de l'indice)
    """
    if est_manquant(texte):
        return None, None
    t = str(texte).strip().upper()
    if source == "dolthub" or (source == "wikipedia" and code_indice == "SP500"):
        return normaliser_symbole(t), "US"
    symbole, _, suffixe = t.rpartition(".")
    if symbole and suffixe in ref.SUFFIXE_VERS_PLACE:
        return normaliser_symbole(symbole), ref.SUFFIXE_VERS_PLACE[suffixe]
    if source == "wikipedia" and "." not in t:
        return normaliser_symbole(t), ref.PLACE_PAR_DEFAUT.get(code_indice)
    return None, None  # suffixe hors périmètre (.HE, .IR) ou absent chez EODHD


def harmoniser_tickers(df: pd.DataFrame, source: str, colonne: str = "ticker") -> tuple[pd.DataFrame, Impact]:
    """R12 : ticker au format de la base, SYMBOLE.PLACE (suffixe EODHD).

    Règle commune aux trois sources : symbole en majuscules, « . » interne
    remplacé par « - » (BRK.B -> BRK-B), suffixe Yahoo ramené au suffixe EODHD
    (.DE -> .XETRA). Une place hors périmètre (Helsinki, Dublin) -> rejet.
    """
    out = df.copy()
    indices = df["code_indice"] if "code_indice" in df.columns else pd.Series(None, index=df.index)
    morceaux = [decouper_ticker(t, source, i) for t, i in zip(df[colonne], indices)]
    out["symbole"] = [s for s, _ in morceaux]
    out["code_place"] = [p for _, p in morceaux]
    rejet = out["symbole"].isna() | out["code_place"].isna()
    out["ticker"] = [f"{s}.{p}" if s and p else None for s, p in morceaux]
    modifies = int(sum(1 for avant, apres, r in zip(df[colonne], out["ticker"], rejet)
                       if not r and str(avant).strip() != apres))
    return separer(out, rejet, "R12", "harmoniser_tickers", "HORS_PERIMETRE",
                   f"source {source} ; {modifies} ticker(s) réécrit(s) au format SYMBOLE.PLACE",
                   valeurs_modifiees=modifies, originales=df)


def harmoniser_secteurs(df: pd.DataFrame, colonne: str = "secteur") -> tuple[pd.DataFrame, Impact]:
    """R13 : libellé de secteur -> code GICS à deux chiffres ; inconnu -> vide (marqué).

    Un secteur inconnu ne fait pas rejeter l'actif : ses cours restent utiles,
    le modèle sait traiter une variable manquante.
    """
    table = {normaliser_libelle(lib): code for code, libs in ref.SECTEURS.items() for lib in libs}
    out = df.copy()
    out["code_secteur"] = df[colonne].map(lambda v: table.get(normaliser_libelle(v))).astype("Int64")
    inconnus = df[colonne].map(lambda v: not est_manquant(v)) & out["code_secteur"].isna()
    vides = int(out["code_secteur"].isna().sum())
    libelles = sorted(set(df.loc[inconnus, colonne].astype(str)))
    return out, Impact("R13", "harmoniser_secteurs", len(df), len(out), None, vides,
                       f"{len(df) - vides} secteur(s) reconnu(s), {vides} marqué(s) vide(s)"
                       + (f" ; libellés inconnus : {', '.join(libelles)}" if libelles else ""))


def convertir_pays_fips(df: pd.DataFrame, colonne: str = "pays") -> tuple[pd.DataFrame, Impact]:
    """R14 : code pays FIPS de GDELT -> ISO 3166-1 de la base (GM -> DE, SP -> ES)."""
    out = df.copy()
    out["code_pays"] = df[colonne].map(lambda v: ref.FIPS_VERS_ISO.get(str(v).strip().upper()))
    modifies = int((out["code_pays"].notna() & (out["code_pays"] != df[colonne])).sum())
    return separer(out, out["code_pays"].isna(), "R14", "convertir_pays_fips", "HORS_PERIMETRE",
                   f"{modifies} code(s) converti(s) ; périmètre : {', '.join(ref.FIPS_VERS_ISO)}",
                   valeurs_modifiees=modifies)


def relier_indicateurs(df: pd.DataFrame, colonne: str = "serie") -> tuple[pd.DataFrame, Impact]:
    """R15 : identifiant de série de la source -> code_indicateur (VIXCLS -> VIX)."""
    out = df.copy()
    out["code_indicateur"] = df[colonne].map(ref.SERIES_INDICATEURS.get)
    return separer(out, out["code_indicateur"].isna(), "R15", "relier_indicateurs", "HORS_PERIMETRE",
                   f"séries connues : {', '.join(ref.SERIES_INDICATEURS)}")


def supprimer_doublons_cle(df: pd.DataFrame, cle: list[str]) -> tuple[pd.DataFrame, Impact]:
    """R16 : une seule ligne par clé naturelle (celle de la contrainte UNIQUE en base).

    Appliquée après les dates et les tickers : « 12/11/2026 » et « 2026-11-12 »,
    « BRK.B » et « BRK-B » sont alors reconnus comme la même clé. La première
    occurrence est gardée, les autres sont isolées dans le fichier des rejets.
    """
    doublon = df.duplicated(subset=cle, keep="first")
    return separer(df, doublon, "R16", "supprimer_doublons_cle", "DOUBLON",
                   f"clé : {', '.join(cle)}")


# =============================================================================
# 04 AGRÉGÉ : périmètre et liens entre sources
# =============================================================================
def filtrer_periode(df: pd.DataFrame, colonne: str, depuis: date) -> tuple[pd.DataFrame, Impact]:
    """R17 : ne garde que la période demandée (option --depuis). Ce n'est pas un rejet."""
    avant = df[colonne] < depuis
    gardees, impact = separer(df, avant, "R17", "filtrer_periode", None,
                              f"{colonne} >= {depuis.isoformat()}")
    return gardees, impact


def relier_actifs(df: pd.DataFrame, tickers_connus: set[str]) -> tuple[pd.DataFrame, Impact]:
    """R18 : un cours n'est gardé que si son ticker est dans l'univers d'actifs."""
    inconnu = ~df["ticker"].isin(tickers_connus)
    inconnus = sorted(set(df.loc[inconnu, "ticker"]))
    return separer(df, inconnu, "R18", "relier_actifs", "ACTIF_INCONNU",
                   f"univers de {len(tickers_connus)} actifs"
                   + (f" ; inconnus : {', '.join(inconnus[:10])}" if inconnus else ""))


def ajouter_etf_suivis(df: pd.DataFrame, etf: list[dict] = None) -> tuple[pd.DataFrame, Impact]:
    """R19 : ajoute à l'univers les ETF suivis, absents des compositions d'indices."""
    etf = ref.ETF_SUIVIS if etf is None else etf
    lignes = pd.DataFrame([{
        "symbole": e["symbole"], "code_place": e["code_place"],
        "ticker": f"{e['symbole']}.{e['code_place']}", "entreprise": e["nom"],
        "code_secteur": pd.NA, "type_actif": "ETF", "etf_energie": e.get("energie", False),
    } for e in etf])
    nouveaux = lignes[~lignes["ticker"].isin(df["ticker"])] if len(lignes) else lignes
    out = pd.concat([df, nouveaux], ignore_index=True) if len(nouveaux) else df.copy()
    return out, Impact("R19", "ajouter_etf_suivis", len(df), len(out), None, len(nouveaux),
                       f"{len(nouveaux)} ETF ajouté(s) : {', '.join(nouveaux['ticker']) if len(nouveaux) else '-'}")


def fusionner_actifs(df: pd.DataFrame) -> tuple[pd.DataFrame, Impact]:
    """R20 : un actif présent dans plusieurs indices ne donne qu'une ligne d'univers.

    TotalEnergies est dans le CAC 40 et l'Euro Stoxx 50 : on garde le nom et
    le secteur de l'indice le plus fiable (S&P 500, puis CAC 40, puis Euro
    Stoxx 50). Les deux appartenances restent dans la composition.
    """
    out = df.copy()
    out["_priorite"] = out["code_indice"].map(ref.PRIORITE_INDICE).fillna(99)
    out = (out.sort_values(["_priorite"], kind="stable")
              .drop_duplicates(subset=["symbole", "code_place"], keep="first")
              .drop(columns="_priorite").sort_index().reset_index(drop=True))
    return out, Impact("R20", "fusionner_actifs", len(df), len(out), None, len(df) - len(out),
                       f"{len(df) - len(out)} appartenance(s) multiple(s) fusionnée(s), "
                       "priorité SP500 > CAC40 > SX5E")


def affecter_marches(df: pd.DataFrame) -> tuple[pd.DataFrame, Impact]:
    """R21 : marché de modélisation de chaque actif (RG1).

    Secteur Énergie ou ETF énergie -> ENERGIE, quelle que soit la place ;
    sinon place US -> US, place de la zone euro -> EU.
    """
    out = df.copy()
    if "type_actif" not in out.columns:
        out["type_actif"] = "ACTION"
    out["type_actif"] = out["type_actif"].fillna("ACTION")
    etf_energie = out["etf_energie"].fillna(False).astype(bool) if "etf_energie" in out.columns \
        else pd.Series(False, index=out.index)
    energie = (out["code_secteur"] == ref.SECTEUR_ENERGIE).fillna(False).astype(bool) | etf_energie

    def marche(place, est_energie):
        if est_energie:
            return "ENERGIE"
        return "US" if place in ref.PLACES_US else "EU"

    out["code_marche"] = [marche(p, e) for p, e in zip(out["code_place"], energie)]
    compte = out["code_marche"].value_counts().to_dict()
    return out, Impact("R21", "affecter_marches", len(df), len(out), None, 0,
                       ", ".join(f"{k} : {v}" for k, v in sorted(compte.items())))
