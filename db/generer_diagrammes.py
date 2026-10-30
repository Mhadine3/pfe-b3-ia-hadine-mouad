"""Génère le MCD et le MLD en SVG à partir de la base réelle (DATABASE_URL).

Colonnes, clés primaires et clés étrangères sont lues dans le catalogue PostgreSQL :
le schéma dessiné ne peut pas s'écarter de db/schema.sql. Seuls la position des
boîtes et le vocabulaire Merise (noms d'associations, cardinalités) sont écrits ici.

Usage : python -m db.generer_diagrammes
Sortie : docs/mcd.svg, docs/mld.svg et docs/mcd_mld.html (page regroupant les deux).
"""
import math
import sys
from pathlib import Path

import psycopg

from sources.common import env

DOCS = Path(__file__).resolve().parent.parent / "docs"
LARGEUR, HAUTEUR = 1600, 1345
X = {"a": 190, "b": 400, "c": 610, "d": 820, "e": 1030, "f": 1235, "g": 1445}
Y = {1: 120, 2: 285, 3: 470, 4: 650, 5: 830, 6: 1040, 7: 1250}

# table -> (nom Merise, colonne, ligne, famille)
ENTITES = {
    "indice": ("INDICE", "a", 1, "ref"),
    "secteur": ("SECTEUR", "c", 1, "ref"),
    "pays": ("PAYS", "e", 1, "ref"),
    "sentiment_quotidien": ("SENTIMENT", "g", 1, "donnee"),
    "cours_quotidien": ("COURS", "a", 3, "donnee"),
    "actif": ("ACTIF", "c", 3, "donnee"),
    "marche": ("MARCHÉ", "e", 3, "ref"),
    "modele": ("MODÈLE", "g", 3, "modele"),
    "source": ("SOURCE", "a", 5, "ref"),
    "evenement_titre": ("ÉVÉNEMENT_TITRE", "c", 5, "donnee"),
    "signal": ("SIGNAL", "e", 5, "modele"),
    "trade_simule": ("TRADE_SIMULÉ", "g", 5, "modele"),
    "execution_chargement": ("EXÉCUTION", "c", 6, "trace"),
    "indicateur": ("INDICATEUR", "a", 7, "ref"),
    "observation_indicateur": ("OBSERVATION", "c", 7, "donnee"),
}
# (nom, colonne, ligne, entité 1, cardinalité 1, entité 2, cardinalité 2)
ASSOCIATIONS = [
    ("APPARTENIR_À", "b", 2, "actif", "0,n", "indice", "0,n"),
    ("CLASSER", "c", 2, "actif", "0,1", "secteur", "0,n"),
    ("ÊTRE_COTÉ_DANS", "d", 2, "actif", "1,1", "pays", "0,n"),
    ("CONCERNER", "f", 1, "sentiment_quotidien", "1,1 (R)", "pays", "0,n"),
    ("AVOIR_COURS", "b", 3, "cours_quotidien", "1,1 (R)", "actif", "0,n"),
    ("RELEVER_DE", "d", 3, "actif", "1,1", "marche", "0,n"),
    ("CIBLER", "f", 3, "modele", "0,1", "marche", "0,n"),
    ("PROVENIR_DE", "a", 4, "cours_quotidien", "1,1 (R)", "source", "0,n"),
    ("SUBIR", "c", 4, "evenement_titre", "1,1 (R)", "actif", "0,n"),
    ("VISER", "d", 4, "signal", "1,1", "actif", "0,n"),
    ("PRODUIRE", "f", 4, "signal", "1,1", "modele", "0,n"),
    ("ATTESTER", "b", 5, "evenement_titre", "1,1", "source", "0,n"),
    ("DÉCLENCHER", "f", 5, "trade_simule", "1,1", "signal", "0,1"),
    ("FOURNIR", "a", 6, "indicateur", "1,1", "source", "0,n"),
    ("TRACER", "b", 6, "execution_chargement", "0,1", "source", "0,n"),
    ("MESURER", "b", 7, "observation_indicateur", "1,1 (R)", "indicateur", "0,n"),
]
TABLE_ASSOCIATION = {"composition_indice": ("b", 2)}  # devient une table au MLD

COULEURS = {
    "fichier": {
        "fond": "#ffffff", "texte": "#1b2733", "trait": "#4d5f71", "secondaire": "#566575",
        "ref": "#e9eef3", "donnee": "#dcebf7", "modele": "#fbeccb", "trace": "#e8e4f2",
        "assoc": "#ffffff", "police": "Segoe UI,Arial,sans-serif",
    },
    "page": {k: f"var(--d-{k})" for k in
             ("fond", "texte", "trait", "secondaire", "ref", "donnee", "modele", "trace", "assoc",
              "police")},
}
LIGNE = 16
ENTETE = 28
PX_PAR_CAR = 7.3


def catalogue(conn) -> dict:
    tables = {}
    for table, colonne, type_sql in conn.execute(
        """
        SELECT table_name, column_name,
               CASE WHEN data_type = 'numeric' THEN format('numeric(%s,%s)', numeric_precision, numeric_scale)
                    WHEN data_type = 'character' THEN format('char(%s)', character_maximum_length)
                    WHEN data_type = 'timestamp with time zone' THEN 'timestamptz'
                    ELSE data_type END
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name IN (SELECT tablename FROM pg_tables WHERE schemaname = 'public')
        ORDER BY table_name, ordinal_position
        """
    ):
        tables.setdefault(table, {"colonnes": [], "pk": [], "fk": []})
        tables[table]["colonnes"].append((colonne, type_sql))

    for table, nature, colonnes, cible in conn.execute(
        """
        SELECT c.conrelid::regclass::text, c.contype::text,
               ARRAY(SELECT a.attname FROM unnest(c.conkey) k
                     JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k),
               c.confrelid::regclass::text
        FROM pg_constraint c
        WHERE c.connamespace = 'public'::regnamespace AND c.contype IN ('p', 'f')
        """
    ):
        if nature == "p":
            tables[table]["pk"] = list(colonnes)
        else:
            tables[table]["fk"].append((colonnes[0], cible))
    return tables


def texte(x, y, contenu, c, taille=13, ancre="start", gras=False, couleur="texte", halo=False, souligne=False):
    style = f"fill:{c[couleur]};font-size:{taille}px"
    if gras:
        style += ";font-weight:600"
    if halo:
        style += f";paint-order:stroke;stroke:{c['fond']};stroke-width:4px;stroke-linejoin:round"
    if souligne:
        style += ";text-decoration:underline"
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{ancre}" style="{style}">{contenu}</text>'


def bord_rect(boite, cible):
    """Point où le segment centre -> cible sort du rectangle."""
    cx, cy, l, h = boite
    dx, dy = cible[0] - cx, cible[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    t = min((l / 2) / abs(dx) if dx else math.inf, (h / 2) / abs(dy) if dy else math.inf)
    return cx + dx * t, cy + dy * t


def bord_ellipse(ellipse, cible):
    cx, cy, rx, ry = ellipse
    dx, dy = cible[0] - cx, cible[1] - cy
    t = 1 / math.hypot(dx / rx, dy / ry)
    return cx + dx * t, cy + dy * t


def segment_touche(p, q, boite, marge=6) -> bool:
    cx, cy, l, h = boite
    for i in range(1, 200):
        x = p[0] + (q[0] - p[0]) * i / 200
        y = p[1] + (q[1] - p[1]) * i / 200
        if abs(x - cx) < l / 2 + marge and abs(y - cy) < h / 2 + marge:
            return True
    return False


def boite_entite(table, attributs):
    _, col, lig, _ = ENTITES[table]
    largeur = max(150, max(len(a) for a, _ in attributs) * PX_PAR_CAR + 26,
                  len(ENTITES[table][0]) * 9 + 26)
    return X[col], Y[lig], largeur, ENTETE + LIGNE * len(attributs) + 10


def attributs_mcd(tables, table):
    """Attributs propres : les clés étrangères deviennent des liens au MCD."""
    info = tables[table]
    fks = {c for c, _ in info["fk"]}
    return [(c, c in info["pk"]) for c, _ in info["colonnes"] if c not in fks]


def _dessiner_boite(boite, nom, attributs, famille, c, mono=False):
    cx, cy, l, h = boite
    x, y = cx - l / 2, cy - h / 2
    s = [
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{l:.1f}" height="{h:.1f}" rx="3" '
        f'style="fill:{c[famille]};stroke:{c["trait"]};stroke-width:1.2"/>',
        f'<line x1="{x:.1f}" y1="{y + ENTETE:.1f}" x2="{x + l:.1f}" y2="{y + ENTETE:.1f}" '
        f'style="stroke:{c["trait"]};stroke-width:1"/>',
        texte(cx, y + 19, nom, c, 13, "middle", gras=True),
    ]
    for i, (a, cle) in enumerate(attributs):
        s.append(texte(x + 10, y + ENTETE + 16 + i * LIGNE, a, c, 12, gras=cle, souligne=cle))
    return s


def mcd(tables, c) -> tuple[str, list[str]]:
    boites = {t: boite_entite(t, attributs_mcd(tables, t)) for t in ENTITES}
    corps, problemes = [], []
    ellipses, cardinalites = [], []
    for nom, col, lig, e1, c1, e2, c2 in ASSOCIATIONS:
        porteuse = nom == "APPARTENIR_À"
        ell = (X[col], Y[lig], 104 if porteuse else max(68, len(nom) * 5.2 + 16), 44 if porteuse else 25)
        ellipses.append((nom, ell))
        for entite, card in ((e1, c1), (e2, c2)):
            b = boites[entite]
            p = bord_ellipse(ell, b[:2])
            q = bord_rect(b, ell[:2])
            corps.append(f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{q[0]:.1f}" y2="{q[1]:.1f}" '
                         f'style="stroke:{c["trait"]};stroke-width:1.3"/>')
            long_ = math.hypot(p[0] - q[0], p[1] - q[1])
            ux, uy = (p[0] - q[0]) / long_, (p[1] - q[1]) / long_
            nx, ny = -uy, ux  # normale au lien, orientée vers le haut ou la droite
            if ny > 0 or (ny == 0 and nx < 0):
                nx, ny = -nx, -ny
            ecart = min(30, long_ / 2)
            lx = q[0] + ux * ecart + nx * (12 + 3.2 * len(card))
            ly = q[1] + uy * ecart + ny * 14 + 4
            cardinalites.append(texte(lx, ly, card, c, 12, "middle", gras=True, halo=True))
            for autre, ab in boites.items():
                if autre not in (e1, e2) and segment_touche(p, q, ab):
                    problemes.append(f"lien {nom}-{entite} traverse {autre}")

    for t, b in boites.items():
        corps += _dessiner_boite(b, ENTITES[t][0], attributs_mcd(tables, t), ENTITES[t][3], c)
    for nom, (cx, cy, rx, ry) in ellipses:
        corps.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" '
                     f'style="fill:{c["assoc"]};stroke:{c["trait"]};stroke-width:1.2"/>')
        if nom == "APPARTENIR_À":
            corps.append(texte(cx, cy - 12, nom, c, 12, "middle", gras=True))
            for i, (a, _) in enumerate(attributs_mcd(tables, "composition_indice")):
                corps.append(texte(cx, cy + 6 + i * 15, a, c, 11, "middle"))
        else:
            corps.append(texte(cx, cy + 4, nom, c, 12, "middle", gras=True))

    corps += cardinalites  # au-dessus de tout : une cardinalité masquée fausserait le schéma

    # légende
    lx, ly = 860, 1075
    corps.append(texte(lx, ly, "Lecture", c, 13, gras=True))
    lignes = [
        "0,n : une occurrence peut être liée à zéro ou plusieurs autres",
        "1,1 : une occurrence est liée à exactement une autre",
        "0,1 : une occurrence est liée à au plus une autre",
        "(R) : identification relative, la clé inclut celle de l'entité liée",
        "Souligné : identifiant",
    ]
    for i, l_ in enumerate(lignes):
        corps.append(texte(lx, ly + 22 + i * 19, l_, c, 12))
    familles = [("ref", "Référentiel"), ("donnee", "Données des sources"),
                ("modele", "Résultats du modèle"), ("trace", "Journal")]
    for i, (f, lib) in enumerate(familles):
        fx = lx + i * 150
        corps.append(f'<rect x="{fx}" y="{ly + 124}" width="16" height="16" rx="2" '
                     f'style="fill:{c[f]};stroke:{c["trait"]}"/>')
        corps.append(texte(fx + 22, ly + 137, lib, c, 11))
    return _svg(corps, "MCD Merise : 15 entités reliées par 16 associations, avec leurs cardinalités.", c), problemes


def boite_table(table, info):
    largeur = max(len(n) * 7.1 + len(t) * 6.6 + 66 for n, t in info["colonnes"])
    largeur = max(largeur, len(table) * 8.4 + 24)
    if table in TABLE_ASSOCIATION:
        col, lig = TABLE_ASSOCIATION[table]
    else:
        _, col, lig, _ = ENTITES[table]
    return X[col], Y[lig], largeur, ENTETE + LIGNE * len(info["colonnes"]) + 10


def mld(tables, c) -> tuple[str, list[str]]:
    noms = list(ENTITES) + list(TABLE_ASSOCIATION)
    boites = {t: boite_table(t, tables[t]) for t in noms}
    corps = [
        f'<defs><marker id="fleche-{c is COULEURS["page"]}" viewBox="0 0 10 10" refX="9" refY="5" '
        f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M0 0 L10 5 L0 10 z" style="fill:{c["trait"]}"/></marker></defs>'
    ]
    problemes = []
    etiquettes = []
    for t in noms:
        for colonne, cible in tables[t]["fk"]:
            a, b = boites[t], boites[cible]
            p, q = bord_rect(a, b[:2]), bord_rect(b, a[:2])
            corps.append(f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{q[0]:.1f}" y2="{q[1]:.1f}" '
                         f'marker-end="url(#fleche-{c is COULEURS["page"]})" '
                         f'style="stroke:{c["trait"]};stroke-width:1.3"/>')
            etiquettes.append(texte((p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 4, colonne, c, 11,
                                    "middle", couleur="secondaire", halo=True))
            for autre, ab in boites.items():
                if autre not in (t, cible) and segment_touche(p, q, ab):
                    problemes.append(f"clé {t}.{colonne} traverse {autre}")

    for t in noms:
        info = tables[t]
        cx, cy, l, h = boites[t]
        famille = ENTITES[t][3] if t in ENTITES else "donnee"
        corps += _dessiner_boite(boites[t], t, [], famille, c)
        x, y = cx - l / 2, cy - h / 2
        fks = {k for k, _ in info["fk"]}
        for i, (nom, type_sql) in enumerate(info["colonnes"]):
            yl = y + ENTETE + 16 + i * LIGNE
            pk = nom in info["pk"]
            tags = ("PK" if pk else "") + (" FK" if nom in fks else "")
            corps.append(texte(x + 8, yl, tags.strip(), c, 10, gras=True, couleur="secondaire"))
            corps.append(texte(x + 44, yl, nom, c, 12, gras=pk))
            corps.append(texte(x + l - 8, yl, type_sql, c, 11, "end", couleur="secondaire"))
    corps += etiquettes
    return _svg(corps, "MLD : 16 tables, chaque flèche va d'une clé étrangère vers la table référencée.", c), problemes


def _svg(corps, description, c) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {LARGEUR} {HAUTEUR}" role="img" '
        f'aria-label="{description}" style="font-family:{c["police"]};background:{c["fond"]}">'
        + "".join(corps) + "</svg>"
    )


def forme_relationnelle(tables) -> str:
    lignes = []
    for table, info in sorted(tables.items()):
        fks = {k for k, _ in info["fk"]}
        champs = []
        for nom, _ in info["colonnes"]:
            libelle = f"#{nom}" if nom in fks else nom
            champs.append(f"<strong>{libelle}</strong>" if nom in info["pk"] else libelle)
        lignes.append(f"<li><code>{table}</code> ({', '.join(champs)})</li>")
    return '<ul class="relations">' + "".join(lignes) + "</ul>"


PAGE = """<title>MCD et MLD Signaux</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
/* Planche technique : les schémas prennent toute la largeur, le texte reste court. */
:root {
  --bg: #f6f8fa; --fg: #1b2733; --muted: #566575; --line: #c9d3dc;
  --d-fond: #ffffff; --d-texte: #1b2733; --d-trait: #4d5f71; --d-secondaire: #566575;
  --d-ref: #e9eef3; --d-donnee: #dcebf7; --d-modele: #fbeccb; --d-trace: #e8e4f2; --d-assoc: #ffffff;
  --d-police: "IBM Plex Sans", "Segoe UI", Arial, sans-serif;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #12181e; --fg: #e4eaf0; --muted: #9aa9b7; --line: #33404c; color-scheme: dark;
  --d-fond: #182028; --d-texte: #e4eaf0; --d-trait: #93a4b4; --d-secondaire: #a5b3c0;
  --d-ref: #25303a; --d-donnee: #1d3a52; --d-modele: #4a3a14; --d-trace: #352e4c; --d-assoc: #182028;
} }
:root[data-theme="dark"] {
  --bg: #12181e; --fg: #e4eaf0; --muted: #9aa9b7; --line: #33404c; color-scheme: dark;
  --d-fond: #182028; --d-texte: #e4eaf0; --d-trait: #93a4b4; --d-secondaire: #a5b3c0;
  --d-ref: #25303a; --d-donnee: #1d3a52; --d-modele: #4a3a14; --d-trace: #352e4c; --d-assoc: #182028;
}
body { background: var(--bg); color: var(--fg); font: 15px/1.55 "IBM Plex Sans", "Segoe UI", Arial, sans-serif; }
main { max-width: 1500px; margin: 0 auto; display: grid; gap: 40px; padding-block: 32px 56px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
h1 { font-size: 28px; margin: 0; text-wrap: balance; }
h2 { font-size: 20px; margin: 0 0 6px; }
header p, section > p { margin: 6px 0 0; color: var(--muted); max-width: 70ch; }
section { min-width: 0; display: grid; gap: 12px; }
figure { margin: 0; min-width: 0; overflow-x: auto; border: 1px solid var(--line); background: var(--d-fond); }
figure svg { display: block; width: 100%; min-width: 1100px; height: auto; }
figcaption { position: sticky; left: 0; padding: 8px 12px; border-top: 1px solid var(--line); color: var(--muted); font-size: 13px; }
.relations { columns: 2 420px; column-gap: 40px; margin: 0; padding: 0; list-style: none; font-size: 14px; }
.relations li { break-inside: avoid; padding: 5px 0; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
code { font-family: "IBM Plex Mono", Consolas, monospace; font-size: .95em; }
</style>
<main>
  <header>
    <h1>MCD et MLD, signaux de trading explicables</h1>
    <p>Modèle Merise de la base PostgreSQL du PFE. Colonnes, clés primaires et clés étrangères sont lues dans le catalogue de la base.</p>
  </header>
  <section id="mcd">
    <h2>Modèle conceptuel (MCD)</h2>
    <figure>@@MCD@@<figcaption>15 entités et 16 associations. ACTIF est au centre : les cours, les événements, les indices, le marché, le pays et les signaux s'y rattachent.</figcaption></figure>
  </section>
  <section id="mld">
    <h2>Modèle logique (MLD)</h2>
    <figure>@@MLD@@<figcaption>16 tables et 17 clés étrangères. L'association n,n APPARTENIR_À devient la table composition_indice ; chaque flèche va de la clé étrangère vers la table référencée.</figcaption></figure>
  </section>
  <section id="relations">
    <h2>Forme relationnelle</h2>
    <p>Clé primaire en gras, clé étrangère précédée de #.</p>
    @@REL@@
  </section>
</main>
"""


def main() -> int:
    with psycopg.connect(env("DATABASE_URL")) as conn:
        tables = catalogue(conn)
    attendues = set(ENTITES) | set(TABLE_ASSOCIATION)
    if attendues != set(tables):
        print("Tables dessinées et tables réelles différentes :", attendues ^ set(tables))
        return 1

    problemes = []
    for nom, fonction in (("mcd", mcd), ("mld", mld)):
        svg, p = fonction(tables, COULEURS["fichier"])
        (DOCS / f"{nom}.svg").write_text(svg, encoding="utf-8")
        problemes += p
    html = (
        PAGE.replace("@@MCD@@", mcd(tables, COULEURS["page"])[0])
        .replace("@@MLD@@", mld(tables, COULEURS["page"])[0])
        .replace("@@REL@@", forme_relationnelle(tables))
    )
    (DOCS / "mcd_mld.html").write_text(html, encoding="utf-8")
    for p in sorted(set(problemes)):
        print("CHEVAUCHEMENT :", p)
    print(f"{len(tables)} tables, {sum(len(t['fk']) for t in tables.values())} clés étrangères")
    return 1 if problemes else 0


if __name__ == "__main__":
    sys.exit(main())
