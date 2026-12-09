"""Vérifications des phases suivantes : décrites dès maintenant, actives plus tard.

Phase 4 : questions de référence des agents (S12) et test de charge (C09).
"""

from __future__ import annotations

from ikerle.modeles import Gravite, Regle

E, M, F = Gravite.ELEVEE, Gravite.MOYENNE, Gravite.FAIBLE


def _a_venir(id_: str, titre: str, gravite: Gravite, methode: str, phase: int, correctif: str) -> Regle:
    return Regle(id=id_, titre=titre, gravite=gravite, owasp=(), methode=methode, motif=titre, conditions="à préciser",
                 correctif=correctif, portee="projet", phase=phase)


REGLES = [
    # S. Solide
    _a_venir("S12", "Questions de référence de l'agent en échec après un changement de prompt ou de modèle", E, "E", 4,
             "corriger le prompt ou revenir au modèle précédent"),
    # C. Scalable
    _a_venir("C09", "Temps de réponse sous charge au-dessus du seuil fixé pour le projet", E, "C", 4, "trouver le goulot avec le test de charge"),
]
