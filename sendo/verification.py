"""``verifier`` : lance les vérifications de Sendo sur un projet, avec le moteur d'Ikerle."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ikerle.modeles import Gravite
from ikerle.moteur import Reglages, Resultat, scanner

from .adaptateurs.base import Journal
from .mesures import OPTIONS, Mesures, Options
from .regles import PROMESSES, SENDO

PHASES_PROMESSES = {"solide": 1, "modifiable": 2, "scalable": 3}


@dataclass
class Verification:
    """Résultat du moteur, plus ce que Sendo a mesuré et les trois notes."""

    resultat: Resultat
    journal: Journal = field(default_factory=Journal)
    mesures: Optional[Mesures] = None
    couts: list = field(default_factory=list)  # CoutAppel de chaque appel au modèle (C10)
    ia: str = ""  # bilan de la revue IA (--ia), vide sans revue
    revue: list = field(default_factory=list)  # cas confirmés ou écartés par la revue IA

    @property
    def notes(self) -> dict[str, Optional[int]]:
        """Une note sur 100 par promesse ; None si aucune de ses vérifications n'est encore active."""
        actives = {r.id[0] for r in SENDO.regles_actives()}
        notes: dict[str, Optional[int]] = {}
        for lettre, promesse in PROMESSES.items():
            if lettre not in actives:
                notes[promesse] = None
                continue
            points = sum(c.gravite.points for c in self.resultat.ouverts if c.regle.startswith(lettre))
            notes[promesse] = max(0, 100 - points)
        return notes

    @property
    def note_globale(self) -> int:
        """La plus faible des notes mesurées : un projet vaut sa promesse la moins tenue."""
        mesurees = [n for n in self.notes.values() if n is not None]
        return min(mesurees) if mesurees else 100

    def echoue(self, seuil: Optional[Gravite]) -> bool:
        return self.resultat.echoue(seuil)


def verifier(
    racine: Path | str,
    changed: bool = False,
    reglages: Optional[Reglages] = None,
    options: Optional[Options] = None,
    aujourd_hui: Optional[dt.date] = None,
) -> Verification:
    racine = Path(racine).resolve()
    reglages = reglages or Reglages.charger(racine, SENDO)
    options = options or Options()
    options.reglages = reglages.brut
    options.changed = changed
    jeton = OPTIONS.set(options)
    try:
        resultat = scanner(racine, seulement_modifies=changed, reglages=reglages, aujourd_hui=aujourd_hui, profil=SENDO)
    finally:
        OPTIONS.reset(jeton)
    mesures = options.mesures
    journal = mesures.journal if mesures else Journal()
    resultat.avertissements.extend(a.texte() for a in journal.absents)
    resultat.avertissements.extend(options.avertissements)
    return Verification(resultat=resultat, journal=journal, mesures=mesures, couts=options.couts)

