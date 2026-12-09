"""Dette : évolution des notes dans le temps (0 token).

Sendo lit ``.sendo/historique.jsonl`` (une ligne par ``sendo verifie``) et, s'il existe,
``.ikerle/historique.jsonl`` pour la note de sécurité. Il garde la dernière mesure de chaque
mois, compare la plus récente à celle du mois précédent et alerte quand une note baisse.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .mesures import SEUILS_PAR_DEFAUT
from .regles import SENDO

PROMESSES = ("solide", "modifiable", "scalable")
NOMS = {"solide": "Solide", "modifiable": "Modifiable", "scalable": "Scalable", "securite": "Sécurité"}
BAISSE_PAR_DEFAUT = SEUILS_PAR_DEFAUT["dette_baisse"]  # points perdus d'un mois à l'autre avant une alerte
JOURS_SANS_MESURE = 31  # au-delà, la tendance est périmée
IGNORES = {"node_modules", ".git", ".venv", "venv", "dist", "build", "__pycache__"}


def _date(texte: object) -> Optional[dt.datetime]:
    if not isinstance(texte, str):
        return None
    try:
        d = dt.datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _note(valeur: object) -> Optional[int]:
    return int(valeur) if isinstance(valeur, (int, float)) and not isinstance(valeur, bool) else None


@dataclass
class Mesure:
    """Une ligne de l'historique : les trois notes, la sécurité si Ikerle l'a mesurée, les problèmes par gravité."""

    date: dt.datetime
    notes: dict[str, Optional[int]]
    compte: dict[str, int] = field(default_factory=dict)

    @property
    def mois(self) -> str:
        return self.date.strftime("%Y-%m")

    @property
    def globale(self) -> Optional[int]:
        mesurees = [n for p, n in self.notes.items() if p in PROMESSES and n is not None]
        return min(mesurees) if mesurees else None

    @property
    def bloquants(self) -> int:
        return self.compte.get("critique", 0) + self.compte.get("élevée", 0)

    def en_json(self) -> dict:
        return {"date": self.date.isoformat(timespec="seconds"), "mois": self.mois, "note": self.globale,
                "notes": dict(self.notes), "compte": dict(self.compte)}


def lire_jsonl(chemin: Path) -> tuple[list[dict], int]:
    """Lignes lisibles et nombre de lignes abîmées (ignorées, jamais bloquantes)."""
    if not chemin.is_file():
        return [], 0
    lignes, abimees = [], 0
    for brute in chemin.read_text(encoding="utf-8", errors="replace").splitlines():
        if not brute.strip():
            continue
        try:
            donnees = json.loads(brute)
        except ValueError:
            abimees += 1
            continue
        if isinstance(donnees, dict) and _date(donnees.get("date")):
            lignes.append(donnees)
        else:
            abimees += 1
    return lignes, abimees


def lire_historique(racine: Path) -> tuple[list[Mesure], int]:
    """Mesures de Sendo, triées par date, avec la note de sécurité d'Ikerle la plus récente à cette date."""
    lignes, abimees = lire_jsonl(racine / SENDO.dossier / "historique.jsonl")
    securite = sorted(((_date(s["date"]), _note(s.get("score"))) for s in lire_jsonl(racine / ".ikerle" / "historique.jsonl")[0]),
                      key=lambda x: x[0])
    mesures = []
    for ligne in lignes:
        date = _date(ligne["date"])
        notes = {p: _note(ligne.get(p)) for p in PROMESSES}
        connues = [s for d, s in securite if d <= date]
        if securite:
            notes["securite"] = connues[-1] if connues else None
        compte = {g: int(ligne[g]) for g in ("critique", "élevée", "moyenne", "faible") if isinstance(ligne.get(g), int)}
        mesures.append(Mesure(date, notes, compte))
    mesures.sort(key=lambda m: m.date)
    return mesures, abimees


def par_mois(mesures: list[Mesure]) -> list[Mesure]:
    """La dernière mesure de chaque mois : c'est elle qui compte pour la tendance."""
    derniere: dict[str, Mesure] = {}
    for m in mesures:
        derniere[m.mois] = m
    return [derniere[mois] for mois in sorted(derniere)]


@dataclass
class Tendance:
    """Où en est un projet, comparé au mois précédent."""

    racine: Path
    mesures: list[Mesure]
    abimees: int = 0
    baisse_max: int = BAISSE_PAR_DEFAUT
    objectif: int = SENDO.objectif
    maintenant: Optional[dt.datetime] = None

    @property
    def projet(self) -> str:
        return self.racine.name

    @property
    def derniere(self) -> Optional[Mesure]:
        return self.mesures[-1] if self.mesures else None

    @property
    def reference(self) -> Optional[Mesure]:
        """Dernière mesure d'un mois précédent ; sinon la mesure précédente du même mois."""
        if not self.derniere:
            return None
        avant = [m for m in self.mesures if m.mois < self.derniere.mois]
        if avant:
            return avant[-1]
        return self.mesures[-2] if len(self.mesures) > 1 else None

    @property
    def depuis(self) -> str:
        ref = self.reference
        if not ref or not self.derniere:
            return ""
        return ref.mois if ref.mois != self.derniere.mois else f"la mesure du {ref.date:%d/%m %H:%M}"

    @property
    def ecarts(self) -> dict[str, Optional[int]]:
        ref, der = self.reference, self.derniere
        if not ref or not der:
            return {}
        return {p: (der.notes[p] - ref.notes[p]) if der.notes.get(p) is not None and ref.notes.get(p) is not None else None
                for p in der.notes}

    @property
    def baisses(self) -> list[str]:
        """Ce qui se dégrade : une note qui perd ``baisse_max`` points ou plus, une promesse qui n'est plus mesurée,
        des problèmes bloquants en plus."""
        ref, der = self.reference, self.derniere
        if not ref or not der:
            return []
        alertes = []
        for p, ecart in self.ecarts.items():
            if ecart is not None and -ecart >= self.baisse_max:
                alertes.append(f"{NOMS[p]} baisse de {-ecart} points depuis {self.depuis} ({ref.notes[p]} → {der.notes[p]})")
            elif ecart is None and ref.notes.get(p) is not None and der.notes.get(p) is None:
                alertes.append(f"{NOMS[p]} n'est plus mesurée depuis {self.depuis} (outil absent ou en échec ?)")
        if der.bloquants > ref.bloquants:
            plus = der.bloquants - ref.bloquants
            alertes.append(f"{plus} problème{'s' if plus > 1 else ''} critique{'s' if plus > 1 else ''} ou élevé{'s' if plus > 1 else ''} "
                           f"de plus depuis {self.depuis}")
        return alertes

    @property
    def remarques(self) -> list[str]:
        """État présent, sans tendance : notes sous l'objectif, mesure trop ancienne, historique abîmé."""
        der = self.derniere
        if not der:
            return ["aucune mesure : lancer sendo verifie"]
        lignes = [f"{NOMS[p]} {n} sous l'objectif de mise en ligne ({self.objectif})"
                  for p, n in der.notes.items() if n is not None and n < self.objectif]
        maintenant = self.maintenant or dt.datetime.now(dt.timezone.utc)
        jours = (maintenant - der.date).days
        if jours > JOURS_SANS_MESURE:
            lignes.append(f"dernière mesure il y a {jours} jours : relancer sendo verifie")
        if self.abimees:
            lignes.append(f"{self.abimees} ligne{'s' if self.abimees > 1 else ''} illisible{'s' if self.abimees > 1 else ''} "
                          "dans l'historique, ignorée(s)")
        return lignes

    @property
    def sens(self) -> str:
        """« se dégrade », « progresse », « stable » ou « première mesure »."""
        if not self.reference:
            return "première mesure" if self.mesures else "jamais mesuré"
        if self.baisses:
            return "se dégrade"
        ecarts = [e for e in self.ecarts.values() if e is not None]
        if ecarts and sum(ecarts) > 0 and min(ecarts) >= 0:
            return "progresse"
        return "stable"

    def en_json(self) -> dict:
        ref = self.reference
        return {"projet": self.projet, "sens": self.sens, "depuis": self.depuis or None,
                "derniere": self.derniere.en_json() if self.derniere else None,
                "reference": ref.en_json() if ref else None, "ecarts": self.ecarts,
                "alertes": self.baisses, "remarques": self.remarques,
                "mois": [m.en_json() for m in par_mois(self.mesures)], "mesures": len(self.mesures)}


def tendance(racine: Path, reglages: Optional[dict] = None, maintenant: Optional[dt.datetime] = None) -> Tendance:
    seuils = (reglages or {}).get("seuils") or {}
    baisse = seuils.get("dette_baisse", BAISSE_PAR_DEFAUT) if isinstance(seuils, dict) else BAISSE_PAR_DEFAUT
    mesures, abimees = lire_historique(racine)
    return Tendance(racine, mesures, abimees, int(baisse) if isinstance(baisse, (int, float)) else BAISSE_PAR_DEFAUT,
                    maintenant=maintenant)


def trouver_projets(dossier: Path, profondeur: int = 2) -> list[Path]:
    """Le dossier lui-même s'il a un historique, sinon ses sous-dossiers (deux niveaux) qui en ont un."""
    if (dossier / SENDO.dossier / "historique.jsonl").is_file():
        return [dossier]
    if profondeur == 0:
        return []
    trouves = []
    try:
        enfants = sorted(p for p in dossier.iterdir() if p.is_dir() and not p.name.startswith(".") and p.name not in IGNORES)
    except OSError:
        return []
    for enfant in enfants:
        trouves += trouver_projets(enfant, profondeur - 1)
    return trouves


def _case(note: Optional[int], largeur: int) -> str:
    return f"{'—' if note is None else note:>{largeur}}"


def ecart_en_mots(e: Optional[int]) -> str:
    return "—" if e is None else ("=" if e == 0 else f"{e:+d}".replace("-", "−"))


def en_texte(t: Tendance, nb_mois: int = 6) -> str:
    lignes = []
    if not t.mesures:
        return f"Sendo dette · {t.projet} · aucune mesure dans {SENDO.dossier}/historique.jsonl : lancer sendo verifie"
    colonnes = [p for p in (*PROMESSES, "securite") if any(p in m.notes for m in t.mesures)]
    mois = par_mois(t.mesures)
    lignes.append(f"Sendo dette · {t.projet} · {len(t.mesures)} mesure{'s' if len(t.mesures) > 1 else ''} "
                  f"du {t.mesures[0].date:%d/%m/%Y} au {t.derniere.date:%d/%m/%Y} · {t.sens}")
    lignes.append("  mois      note  " + "  ".join(f"{NOMS[p]:>10}" for p in colonnes) + "  bloquants")
    for m in mois[-nb_mois:]:
        lignes.append(f"  {m.mois}  {_case(m.globale, 4)}  " + "  ".join(_case(m.notes.get(p), 10) for p in colonnes)
                      + f"  {m.bloquants:>9}")
    if t.reference:
        lignes.append(f"  Depuis {t.depuis} : " + ", ".join(f"{NOMS[p].lower()} {ecart_en_mots(t.ecarts.get(p))}" for p in colonnes))
    lignes += [f"! {a}" for a in t.baisses]
    lignes += [f"~ {r}" for r in t.remarques]
    return "\n".join(lignes)


def bilan_en_texte(tendances: list[Tendance]) -> str:
    """Une ligne par projet, pour le bilan de début de mois."""
    lignes = [f"Sendo dette · bilan de {len(tendances)} projet{'s' if len(tendances) > 1 else ''}"]
    for t in tendances:
        der = t.derniere
        notes = " · ".join(f"{NOMS[p]} {_case(der.notes.get(p), 0).strip()}" for p in der.notes) if der else "aucune mesure"
        lignes.append(f"  {t.projet:<16} {t.sens:<16} {notes}" + (f" · {der.date:%d/%m/%Y}" if der else ""))
    degradees = [t for t in tendances if t.baisses]
    for t in degradees:
        lignes += [f"! {t.projet} : {a}" for a in t.baisses]
    lignes.append(f"{len(degradees)} se dégrade{'nt' if len(degradees) > 1 else ''}, "
                  f"{sum(1 for t in tendances if t.sens == 'progresse')} progresse(nt), "
                  f"{sum(1 for t in tendances if t.sens in ('stable', 'première mesure'))} stable(s) ou première mesure.")
    return "\n".join(lignes)
