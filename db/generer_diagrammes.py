"""Génère les diagrammes Merise du projet : MCD et MLD, en SVG et PNG.

Le MCD est décrit ci-dessous en Python (entités, associations, cardinalités).
Le MLD n'est PAS décrit à la main : il est DÉDUIT du MCD en appliquant les
règles de passage du cours :
  - une entité devient une table, son identifiant devient la clé primaire ;
  - une association avec une patte x,1 (0,1 ou 1,1) devient une clé étrangère
    dans la table du côté x,1 ;
  - une association x,n - x,n devient une table d'association dont la clé
    primaire est composée des deux identifiants (et des propriétés qui
    complètent la clé, ici date_debut) ; ses propriétés deviennent des colonnes.
Le MLD obtenu est ensuite comparé au MPD (db/schema.sql) : toute table ou
colonne manquante d'un côté ou de l'autre est signalée.

Prérequis : Graphviz (commande `dot`), à installer une fois :
  Linux : sudo apt install graphviz   macOS : brew install graphviz
  Windows : winget install graphviz
Sans Graphviz, le script écrit quand même les fichiers .dot (lisibles sur
https://dreampuf.github.io/GraphvizOnline) ; les SVG/PNG sont versionnés dans docs/.

Usage :
    python db/generer_diagrammes.py
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DOCS = RACINE / "docs"
SCHEMA = RACINE / "db" / "schema.sql"


# -----------------------------------------------------------------------------
# 1. Le MCD : entités (identifiant en premier) et associations
# -----------------------------------------------------------------------------
@dataclass
class Entite:
    nom: str                 # nom de l'entité (et de la table)
    identifiant: list[str]   # propriété(s) identifiante(s), soulignées
    proprietes: list[str]    # autres propriétés (jamais de clé étrangère)
    groupe: str = ""


@dataclass
class Patte:
    entite: str
    cardinalite: str         # "0,1", "1,1", "0,n" ou "1,n"
    colonne_fk: str | None = None  # nom de la colonne si la patte est x,1 (défaut : identifiant cible)


@dataclass
class Association:
    nom: str                 # un verbe
    pattes: list[Patte]
    proprietes: list[str] = field(default_factory=list)
    table: str | None = None          # nom de la table si x,n - x,n
    cle_en_plus: list[str] = field(default_factory=list)  # propriétés qui complètent la clé


ENTITES = [
    # Référentiels
    Entite("marche", ["code_marche"], ["libelle", "description"], "ref"),
    Entite("pays", ["code_pays"], ["code_fips", "nom", "zone_euro"], "ref"),
    Entite("place_cotation", ["code_place"], ["nom", "devise", "fuseau_horaire"], "ref"),
    Entite("secteur", ["code_secteur"], ["libelle_gics", "libelle_fr"], "ref"),
    Entite("indice", ["code_indice"], ["nom", "url_wikipedia"], "ref"),
    Entite("source_donnees", ["code_source"], ["nom", "nature", "url", "licence", "priorite_cours"], "ref"),
    Entite("motif_rejet", ["code_motif"], ["libelle"], "ref"),
    # Univers et faits
    Entite("actif", ["id_actif"], ["symbole", "ticker", "nom", "type_actif"], "fait"),
    Entite("cours_quotidien", ["id_cours"],
           ["jour", "ouverture", "plus_haut", "plus_bas", "cloture", "cloture_ajustee", "volume"], "fait"),
    Entite("indicateur", ["code_indicateur"],
           ["libelle", "unite", "frequence", "perimetre", "code_serie", "delai_publication_jours"], "fait"),
    Entite("observation_indicateur", ["id_observation"],
           ["date_observation", "valeur", "date_disponibilite"], "fait"),
    Entite("sentiment_quotidien", ["id_sentiment"],
           ["jour", "nb_evenements", "nb_mentions", "ton_moyen", "goldstein_moyen"], "fait"),
    # Journal
    Entite("execution_chargement", ["id_execution"],
           ["etape", "fichier_brut", "debut", "fin", "statut", "lignes_lues", "lignes_ecrites",
            "lignes_deja_presentes", "message"], "journal"),
    # Bloc 2
    Entite("modele", ["id_modele"],
           ["nom", "version", "algorithme", "date_entrainement", "debut_apprentissage",
            "fin_apprentissage", "hyperparametres", "metriques"], "bloc2"),
    Entite("signal", ["id_signal"],
           ["jour", "decision", "probabilite_hausse", "explication", "resume_explication", "cree_le"], "bloc2"),
    Entite("trade_simule", ["id_trade"],
           ["sens", "date_entree", "prix_entree", "quantite", "date_sortie", "prix_sortie", "frais",
            "rendement"], "bloc2"),
]

ASSOCIATIONS = [
    Association("RATTACHER", [Patte("actif", "1,1"), Patte("marche", "0,n")]),
    Association("COTER", [Patte("actif", "1,1"), Patte("place_cotation", "0,n")]),
    Association("SITUER", [Patte("place_cotation", "1,1"), Patte("pays", "0,n")]),
    Association("CLASSER", [Patte("actif", "0,1"), Patte("secteur", "0,n")]),
    Association("APPARTENIR", [Patte("actif", "0,n"), Patte("indice", "1,n")],
                proprietes=["date_debut", "date_fin"], table="composition_indice",
                cle_en_plus=["date_debut"]),
    Association("CONCERNER", [Patte("cours_quotidien", "1,1"), Patte("actif", "0,n")]),
    Association("PROVENIR", [Patte("cours_quotidien", "1,1"), Patte("source_donnees", "0,n")]),
    Association("FOURNIR", [Patte("indicateur", "1,1"), Patte("source_donnees", "0,n")]),
    Association("MESURER", [Patte("observation_indicateur", "1,1"), Patte("indicateur", "0,n")]),
    Association("DÉCRIRE", [Patte("sentiment_quotidien", "1,1"), Patte("pays", "0,n")]),
    Association("TRACER", [Patte("execution_chargement", "0,1"), Patte("source_donnees", "0,n")]),
    Association("REJETER", [Patte("execution_chargement", "0,n"), Patte("motif_rejet", "0,n")],
                proprietes=["nb_lignes"], table="rejet_chargement"),
    Association("SPÉCIALISER", [Patte("modele", "0,1"), Patte("marche", "0,n")]),
    Association("ÉMETTRE", [Patte("signal", "1,1"), Patte("modele", "0,n")]),
    Association("VISER", [Patte("signal", "1,1"), Patte("actif", "0,n")]),
    Association("DÉCLENCHER", [Patte("trade_simule", "1,1"), Patte("signal", "0,1")]),
]

COULEURS = {"ref": "#E8F1FB", "fait": "#EAF6EA", "journal": "#FFF4E0", "bloc2": "#F3EAF8"}


# -----------------------------------------------------------------------------
# 2. Passage MCD -> MLD (règles du cours, appliquées automatiquement)
# -----------------------------------------------------------------------------
@dataclass
class Colonne:
    nom: str
    pk: bool = False
    fk: str | None = None       # table référencée
    nullable: bool = False
    unique: bool = False


@dataclass
class Table:
    nom: str
    colonnes: list[Colonne]
    groupe: str = ""


def deduire_mld() -> dict[str, Table]:
    ent = {e.nom: e for e in ENTITES}
    tables: dict[str, Table] = {}
    for e in ENTITES:
        cols = [Colonne(c, pk=True) for c in e.identifiant] + [Colonne(c) for c in e.proprietes]
        tables[e.nom] = Table(e.nom, cols, e.groupe)

    for a in ASSOCIATIONS:
        cotes_1 = [p for p in a.pattes if p.cardinalite.endswith(",1")]
        if cotes_1:
            # Patte x,1 : clé étrangère dans la table de ce côté, vers l'autre entité
            porteur = cotes_1[0]
            autre = next(p for p in a.pattes if p is not porteur)
            cible = ent[autre.entite]
            for ident in cible.identifiant:
                tables[porteur.entite].colonnes.append(Colonne(
                    porteur.colonne_fk or ident, fk=cible.nom,
                    nullable=porteur.cardinalite == "0,1",
                    # 1,1 - 0,1 : la clé étrangère est unique (un signal, au plus un trade)
                    unique=autre.cardinalite == "0,1",
                ))
            for prop in a.proprietes:
                tables[porteur.entite].colonnes.append(Colonne(prop))
        else:
            # x,n - x,n : table d'association, clé composée des deux identifiants
            cols = []
            for p in a.pattes:
                for ident in ent[p.entite].identifiant:
                    cols.append(Colonne(ident, pk=True, fk=p.entite))
            for prop in a.proprietes:
                cols.append(Colonne(prop, pk=prop in a.cle_en_plus,
                                    nullable=prop not in a.cle_en_plus and prop.endswith("_fin")))
            tables[a.table or a.nom.lower()] = Table(a.table or a.nom.lower(), cols, "assoc")
    return tables


# -----------------------------------------------------------------------------
# 3. Contrôle de cohérence MLD / MPD (db/schema.sql)
# -----------------------------------------------------------------------------
def colonnes_mpd() -> dict[str, set[str]]:
    sql = SCHEMA.read_text(encoding="utf-8")
    tables = {}
    for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", sql, re.S):
        cols = set()
        for ligne in m.group(2).splitlines():
            ligne = ligne.strip()
            mot = re.match(r"([a-z_]+)\s", ligne)
            if mot and mot.group(1) not in ("constraint", "primary", "unique", "check"):
                cols.add(mot.group(1))
        tables[m.group(1)] = cols
    return tables


def verifier(mld: dict[str, Table]) -> int:
    mpd = colonnes_mpd()
    ecarts = 0
    for nom in sorted(set(mld) | set(mpd)):
        if nom not in mpd:
            print(f"  ÉCART : table {nom} du MLD absente du MPD"); ecarts += 1; continue
        if nom not in mld:
            print(f"  ÉCART : table {nom} du MPD absente du MLD"); ecarts += 1; continue
        a, b = {c.nom for c in mld[nom].colonnes}, mpd[nom]
        for c in sorted(a - b):
            print(f"  ÉCART : {nom}.{c} dans le MLD, pas dans le MPD"); ecarts += 1
        for c in sorted(b - a):
            print(f"  ÉCART : {nom}.{c} dans le MPD, pas dans le MLD"); ecarts += 1
    return ecarts


# -----------------------------------------------------------------------------
# 4. Rendu Graphviz
# -----------------------------------------------------------------------------
def _e(t: str) -> str:
    return html.escape(t, quote=True)


# Propriétés calculées (dérivées d'autres propriétés) : marquées « (calc) » sur le MCD,
# comme dans le dictionnaire des données (docs/modele_donnees.md).
CALCULEES = {"ticker", "rendement", "date_disponibilite"}


def _propriete(p: str) -> str:
    return f"<I>{_e(p)} (calc)</I>" if p in CALCULEES else _e(p)


# MCD réduit, pour le rapport E1 : le cœur univers et cours, identifiants seuls.
# Extrait des mêmes listes ENTITES et ASSOCIATIONS : il ne peut pas diverger du MCD complet.
ENTITES_REDUIT = ["marche", "secteur", "indice", "actif", "cours_quotidien", "source_donnees"]


def dot_mcd(noms: list[str] | None = None) -> str:
    entites = [e for e in ENTITES if noms is None or e.nom in noms]
    associations = [a for a in ASSOCIATIONS if noms is None or all(p.entite in noms for p in a.pattes)]
    titre = (f"MCD (Merise) : {len(ENTITES)} entités, {len(ASSOCIATIONS)} associations ; (calc) = propriété calculée"
             if noms is None else
             f"MCD réduit : {len(entites)} entités sur {len(ENTITES)}, {len(associations)} associations sur "
             f"{len(ASSOCIATIONS)} (identifiants seuls)")
    # MCD complet : placement libre (neato) ; MCD réduit : de gauche à droite (dot), plus compact.
    placement = ('layout=neato, overlap=false, splines=true, sep="+12",' if noms is None else
                 'layout=dot, rankdir=LR, nodesep=0.2, ranksep=0.3,')
    l = ['graph MCD {', f'  graph [{placement}'
         f' fontname="Helvetica", label="{titre}",'
         ' labelloc=t, fontsize=20];',
         '  node [fontname="Helvetica", fontsize=10];', '  edge [fontname="Helvetica", fontsize=11, fontcolor="#B00020"];']
    for e in entites:
        lignes = "".join(f'<TR><TD ALIGN="LEFT"><U>{_e(i)}</U></TD></TR>' for i in e.identifiant)
        if noms is None:
            lignes += "".join(f'<TR><TD ALIGN="LEFT">{_propriete(p)}</TD></TR>' for p in e.proprietes)
        l.append(f'  {e.nom} [shape=plain, label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" '
                 f'CELLPADDING="3" BGCOLOR="{COULEURS[e.groupe]}"><TR><TD BGCOLOR="#33475B">'
                 f'<FONT COLOR="white"><B>{_e(e.nom.upper())}</B></FONT></TD></TR>'
                 f'<HR/>{lignes}</TABLE>>];')
    for i, a in enumerate(associations):
        props = "".join(f"<BR/><FONT POINT-SIZE='9'>{_e(p)}</FONT>" for p in a.proprietes)
        l.append(f'  a{i} [shape=ellipse, style=filled, fillcolor="#FFFFFF", '
                 f'label=<<B>{_e(a.nom)}</B>{props}>];')
        for k, p in enumerate(a.pattes):
            # la cardinalité est écrite côté entité
            if noms is not None and k == 0:
                # MCD réduit (dot) : la 1re patte à gauche de l'association, pour une lecture en chaîne
                l.append(f'  {p.entite} -- a{i} [taillabel="{p.cardinalite}", labeldistance=1.6, labelangle=30];')
            else:
                l.append(f'  a{i} -- {p.entite} [headlabel="{p.cardinalite}", labeldistance=2.2, labelangle=20, len=1.1];')
    l.append("}")
    return "\n".join(l)


def dot_mld(mld: dict[str, Table]) -> str:
    l = ['digraph MLD {', '  graph [rankdir=LR, splines=true, nodesep=0.35, ranksep=1.1, fontname="Helvetica",'
         ' label="MLD : clé primaire soulignée, # = clé étrangère", labelloc=t, fontsize=20];',
         '  node [shape=plain, fontname="Helvetica", fontsize=10];', '  edge [color="#55657A", arrowhead=normal];']
    nb_fk = 0
    for t in mld.values():
        rows = ""
        for c in t.colonnes:
            txt = ("#" if c.fk else "") + c.nom + ("  (nul)" if c.nullable else "") + ("  (unique)" if c.unique else "")
            txt = _e(txt)
            if c.pk:
                txt = f"<U>{txt}</U>"
            rows += f'<TR><TD ALIGN="LEFT" PORT="{c.nom}">{txt}</TD></TR>'
        coul = COULEURS.get(t.groupe, "#FDECEC")
        l.append(f'  {t.nom} [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" '
                 f'BGCOLOR="{coul}"><TR><TD BGCOLOR="#33475B"><FONT COLOR="white"><B>{_e(t.nom)}</B>'
                 f'</FONT></TD></TR><HR/>{rows}</TABLE>>];')
    for t in mld.values():
        for c in t.colonnes:
            if c.fk:
                nb_fk += 1
                l.append(f'  {t.nom}:{c.nom} -> {c.fk};')
    l[1] = l[1].replace("clé étrangère", f"clé étrangère ({len(mld)} tables, {nb_fk} clés étrangères)")
    l.append("}")
    return "\n".join(l)


def rendre(nom: str, source: str) -> None:
    chemin = DOCS / f"{nom}.dot"
    chemin.write_text(source, encoding="utf-8")
    if not shutil.which("dot"):
        print(f"  {chemin.name} écrit ; Graphviz absent : SVG/PNG non régénérés")
        return
    for fmt, opts in (("svg", []), ("png", ["-Gdpi=110"])):
        subprocess.run(["dot", f"-T{fmt}", *opts, str(chemin), "-o", str(DOCS / f"{nom}.{fmt}")], check=True)
    print(f"  docs/{nom}.svg et docs/{nom}.png générés")


def main() -> int:
    DOCS.mkdir(exist_ok=True)
    mld = deduire_mld()
    nb_fk = sum(1 for t in mld.values() for c in t.colonnes if c.fk)
    print(f"MCD : {len(ENTITES)} entités, {len(ASSOCIATIONS)} associations")
    print(f"MLD déduit : {len(mld)} tables, {nb_fk} clés étrangères")
    print("Contrôle MLD / MPD (db/schema.sql) :")
    ecarts = verifier(mld)
    print("  aucun écart" if not ecarts else f"  {ecarts} écart(s)")
    rendre("mcd", dot_mcd())
    rendre("mcd_reduit", dot_mcd(ENTITES_REDUIT))
    rendre("mld", dot_mld(mld))
    return 1 if ecarts else 0


if __name__ == "__main__":
    sys.exit(main())
