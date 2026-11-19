"""Schémas des réponses (Pydantic).

FastAPI ne renvoie que les champs déclarés ici : une colonne ajoutée en base
n'est pas exposée par accident (OWASP API3, exposition excessive). Les
identifiants techniques internes (id_actif, id_modele, id_signal...) ne sont
pas exposés : un actif est désigné par son ticker.
Chaque schéma porte un exemple réaliste, repris dans la documentation OpenAPI.
"""
from datetime import date, datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


def exemple(donnees: dict) -> ConfigDict:
    return ConfigDict(json_schema_extra={"examples": [donnees]})


class Page(BaseModel, Generic[T]):
    """Une page de résultats. Pour la suivante, rappeler avec offset=offset_suivant."""
    total: int = Field(description="Nombre total de lignes correspondant aux filtres")
    limit: int = Field(description="Taille de page demandée")
    offset: int = Field(description="Rang de la première ligne de la page (0 = début)")
    offset_suivant: int | None = Field(description="offset de la page suivante, null si dernière page")
    elements: list[T]


class Erreur(BaseModel):
    model_config = exemple({"detail": "Clé d'API invalide."})
    detail: str = Field(description="Message d'erreur lisible, sans détail technique")


class DetailValidation(BaseModel):
    type: str = Field(description="Type d'erreur de validation")
    loc: list[str | int] = Field(description="Emplacement du paramètre fautif")
    msg: str
    input: Any = None


class ErreurValidation(BaseModel):
    """Réponse 422 : un ou plusieurs paramètres mal formés."""
    detail: list[DetailValidation]


class Sante(BaseModel):
    model_config = exemple({"statut": "ok", "base": "joignable", "dernier_jour_dataset": "2026-11-16",
                            "dernier_chargement_reussi": "2026-11-17T06:12:40+01:00"})
    statut: str = Field(description="ok, ou degrade si la base ne répond pas")
    base: str = Field(description="joignable, injoignable ou non_configuree")
    dernier_jour_dataset: date | None = Field(None, description="Dernier jour présent dans dataset_quotidien")
    dernier_chargement_reussi: datetime | None = Field(None, description="Fin du dernier chargement en succès")


class Moi(BaseModel):
    model_config = exemple({"profil": "lecteur", "nom_cle": "media-redaction",
                            "routes_admin": False})
    profil: str = Field(description="lecteur ou admin")
    nom_cle: str = Field(description="Identifiant technique de la clé (non nominatif)")
    routes_admin: bool = Field(description="Vrai si la clé ouvre les routes d'administration")


# ----------------------------- Référentiels ---------------------------------
class Marche(BaseModel):
    model_config = exemple({"code_marche": "ENERGIE", "libelle": "Énergie",
                            "description": "Valeurs et ETF du secteur énergie, toutes places",
                            "nb_actifs": 7})
    code_marche: str
    libelle: str
    description: str | None
    nb_actifs: int = Field(description="Nombre d'actifs rattachés au marché")


class Place(BaseModel):
    model_config = exemple({"code_place": "PA", "nom": "Euronext Paris", "devise": "EUR",
                            "fuseau_horaire": "Europe/Paris", "code_pays": "FR"})
    code_place: str = Field(description="Suffixe du ticker EODHD")
    nom: str
    devise: str
    fuseau_horaire: str
    code_pays: str


class Secteur(BaseModel):
    model_config = exemple({"code_secteur": 10, "libelle_gics": "Energy", "libelle_fr": "Énergie"})
    code_secteur: int = Field(description="Code GICS à deux chiffres")
    libelle_gics: str
    libelle_fr: str


class Indice(BaseModel):
    model_config = exemple({"code_indice": "CAC40", "nom": "CAC 40", "nb_actifs": 40})
    code_indice: str
    nom: str
    nb_actifs: int = Field(description="Nombre d'actifs actuellement membres")


class Pays(BaseModel):
    model_config = exemple({"code_pays": "FR", "nom": "France", "zone_euro": True})
    code_pays: str = Field(description="Code ISO 3166-1 alpha-2")
    nom: str
    zone_euro: bool


class Actif(BaseModel):
    model_config = exemple({"ticker": "TTE.PA", "symbole": "TTE", "nom": "TotalEnergies",
                            "type_actif": "ACTION", "code_place": "PA", "code_marche": "ENERGIE",
                            "code_secteur": 10, "secteur": "Énergie",
                            "indices": ["CAC40", "SX5E"]})
    ticker: str = Field(description="Ticker au format EODHD : symbole.place")
    symbole: str
    nom: str
    type_actif: str = Field(description="ACTION ou ETF")
    code_place: str
    code_marche: str
    code_secteur: int | None
    secteur: str | None = Field(description="Libellé français du secteur GICS")
    indices: list[str] = Field(description="Indices dont l'actif est membre aujourd'hui")


# ----------------------------- Données --------------------------------------
class Cours(BaseModel):
    model_config = exemple({"jour": "2026-11-16", "ouverture": 58.12, "plus_haut": 58.94,
                            "plus_bas": 57.80, "cloture": 58.61, "cloture_ajustee": 58.61,
                            "volume": 4123500, "source": "eodhd"})
    jour: date
    ouverture: float
    plus_haut: float
    plus_bas: float
    cloture: float
    cloture_ajustee: float | None = Field(description="Fournie par EODHD seulement")
    volume: int
    source: str = Field(description="Source retenue pour ce jour (priorité RG11)")


class Indicateur(BaseModel):
    model_config = exemple({"code_indicateur": "WTI", "libelle": "Pétrole brut WTI (Cushing)",
                            "unite": "USD/baril", "frequence": "J", "perimetre": "US",
                            "source": "fred", "delai_publication_jours": 1,
                            "derniere_observation": "2026-11-13"})
    code_indicateur: str
    libelle: str
    unite: str
    frequence: str = Field(description="J (quotidien) ou M (mensuel)")
    perimetre: str = Field(description="US, ZONE_EURO ou MONDE")
    source: str
    delai_publication_jours: int
    derniere_observation: date | None


class Observation(BaseModel):
    model_config = exemple({"date_observation": "2026-11-13", "valeur": 71.42,
                            "date_disponibilite": "2026-11-14"})
    date_observation: date = Field(description="Pour une série mensuelle : 1er jour du mois")
    valeur: float
    date_disponibilite: date = Field(description="Premier jour où la valeur est connue (RG15)")


class Sentiment(BaseModel):
    model_config = exemple({"code_pays": "FR", "jour": "2026-11-15", "nb_evenements": 18342,
                            "nb_mentions": 121904, "ton_moyen": -2.4183, "goldstein_moyen": 0.412})
    code_pays: str
    jour: date
    nb_evenements: int
    nb_mentions: int
    ton_moyen: float | None = Field(description="Ton moyen GDELT, de -100 à 100")
    goldstein_moyen: float | None = Field(description="Score Goldstein moyen, de -10 à 10")


class LigneDataset(BaseModel):
    model_config = exemple({
        "ticker": "XOM.US", "jour": "2026-11-16", "code_marche": "ENERGIE", "code_place": "US",
        "code_pays": "US", "code_secteur": 10, "type_actif": "ACTION",
        "ouverture": 117.30, "plus_haut": 118.45, "plus_bas": 116.90, "cloture": 118.02,
        "cloture_ajustee": 118.02, "volume": 15230400, "source_cours": "eodhd",
        "vix": 16.21, "petrole_wti": 71.42, "petrole_brent": 75.10, "gaz_henry_hub": 3.12,
        "taux_fed": 4.33, "inflation_zone_euro": 2.1, "sentiment_jour": "2026-11-15",
        "nb_evenements": 98211, "nb_mentions": 702133, "ton_moyen": -2.9134,
        "goldstein_moyen": 0.287})
    ticker: str
    jour: date
    code_marche: str
    code_place: str
    code_pays: str
    code_secteur: int | None
    type_actif: str
    ouverture: float
    plus_haut: float
    plus_bas: float
    cloture: float
    cloture_ajustee: float | None
    volume: int
    source_cours: str
    vix: float | None = Field(description="Dernière valeur disponible au jour J (RG15)")
    petrole_wti: float | None
    petrole_brent: float | None
    gaz_henry_hub: float | None
    taux_fed: float | None
    inflation_zone_euro: float | None
    sentiment_jour: date | None = Field(description="Jour du sentiment retenu, strictement avant J (RG16)")
    nb_evenements: int | None
    nb_mentions: int | None
    ton_moyen: float | None
    goldstein_moyen: float | None


class Signal(BaseModel):
    model_config = exemple({
        "ticker": "TTE.PA", "jour": "2026-11-16", "decision": "ACHAT", "probabilite_hausse": 0.6412,
        "resume_explication": "Hausse du Brent sur 5 jours et ton de l'actualité française en amélioration.",
        "explication": {"petrole_brent": 0.21, "ton_moyen": 0.08, "vix": -0.03},
        "modele": "xgb_energie", "version_modele": "1.0", "code_marche_modele": "ENERGIE"})
    ticker: str
    jour: date
    decision: str = Field(description="ACHAT, VENTE ou NEUTRE")
    probabilite_hausse: float
    resume_explication: str = Field(description="Phrase lisible destinée au média")
    explication: dict[str, Any] = Field(description="Contribution de chaque variable (valeurs SHAP)")
    modele: str
    version_modele: str
    code_marche_modele: str | None = Field(description="Marché du modèle, null pour le modèle global")


class Trade(BaseModel):
    model_config = exemple({
        "ticker": "TTE.PA", "jour_signal": "2026-11-16", "sens": "LONG", "date_entree": "2026-11-17",
        "prix_entree": 58.70, "quantite": 100.0, "date_sortie": None, "prix_sortie": None,
        "frais": 1.5, "rendement": None})
    ticker: str
    jour_signal: date
    sens: str = Field(description="LONG ou SHORT")
    date_entree: date
    prix_entree: float
    quantite: float
    date_sortie: date | None
    prix_sortie: float | None
    frais: float
    rendement: float | None = Field(description="null tant que le trade est ouvert")


# ----------------------------- Administration -------------------------------
class Rejet(BaseModel):
    motif: str
    libelle: str
    nb_lignes: int


class Chargement(BaseModel):
    model_config = exemple({
        "id_execution": 412, "etape": "eodhd", "source": "eodhd",
        "fichier_brut": "data/raw/eodhd/20261117T061002_eod.csv",
        "debut": "2026-11-17T06:10:05+01:00", "fin": "2026-11-17T06:10:09+01:00", "statut": "SUCCES",
        "lignes_lues": 1260, "lignes_ecrites": 6, "lignes_deja_presentes": 1252,
        "message": None,
        "rejets": [{"motif": "INCOHERENCE_OHLC",
                    "libelle": "Bougie incohérente (plus haut < plus bas, ouverture ou clôture hors bornes)",
                    "nb_lignes": 2}]})
    id_execution: int = Field(description="Numéro de l'exécution dans le journal des chargements")
    etape: str
    source: str | None
    fichier_brut: str | None = Field(description="Chemin relatif dans data/raw")
    debut: datetime
    fin: datetime | None
    statut: str = Field(description="EN_COURS, SUCCES ou ECHEC")
    lignes_lues: int
    lignes_ecrites: int
    lignes_deja_presentes: int = Field(description="Lignes valides ignorées car déjà en base (idempotence)")
    message: str | None
    rejets: list[Rejet] = Field(description="Lignes rejetées, par motif")


class EcartSources(BaseModel):
    model_config = exemple({"ticker": "AAPL.US", "jour": "2025-06-02", "source_1": "dolthub",
                            "cloture_1": 201.70, "source_2": "eodhd", "cloture_2": 201.45,
                            "ecart_pct": 0.1241})
    ticker: str
    jour: date
    source_1: str
    cloture_1: float
    source_2: str
    cloture_2: float
    ecart_pct: float = Field(description="Écart de clôture en % de la clôture de source_2")
