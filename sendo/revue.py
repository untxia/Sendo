"""Revue IA économe des cas « à vérifier » : ``sendo verifie --ia ollama --budget 20000``.

Elle passe par le triage d'Ikerle (Ollama d'abord, Haiku en secours, secrets masqués, cache et plafond de
tokens) et n'envoie que quelques lignes autour de chaque cas douteux, jamais tout le dépôt.
"""

from __future__ import annotations

from typing import Optional

from ikerle.modeles import Confiance
from ikerle.triage_ia import TriageIA

from .regles import PAR_ID, SENDO
from .verification import Verification

CONTEXTE = 8  # lignes avant et après le cas


def extrait(v: Verification, chemin: str, ligne: int) -> str:
    try:
        lignes = (v.resultat.racine / chemin).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return ""
    debut, fin = max(0, ligne - 1 - CONTEXTE), min(len(lignes), ligne + CONTEXTE)
    return "\n".join(f"{n + 1:>5} {lignes[n]}" for n in range(debut, fin))


def revoir(v: Verification, ia: str, budget: int, triage: Optional[TriageIA] = None) -> TriageIA:
    triage = triage or TriageIA(v.resultat.racine, SENDO, ia=ia, budget=budget)
    if triage.disponible:
        for c in [c for c in v.resultat.ouverts if c.confiance == Confiance.A_VERIFIER]:
            texte = extrait(v, c.chemin, c.ligne)
            if not texte:
                continue
            regle = PAR_ID.get(c.regle)
            question = (f"Vérification {c.regle} de Sendo ({regle.titre if regle else ''}) : {c.message}\n"
                        f"Correctif proposé : {c.correctif}\nLe problème est-il réel dans cet extrait de {c.chemin} ?")
            verdict = triage.juger(question, texte)
            if verdict is None:
                continue
            if verdict.verdict == "confirme":
                c.confiance = Confiance.SURE
                v.revue.append(f"{c.regle} {c.chemin}:{c.ligne} confirmé par la revue IA : {verdict.raison}")
            elif verdict.verdict == "faux_positif":
                c.confiance = Confiance.FAUX_POSITIF
                v.revue.append(f"{c.regle} {c.chemin}:{c.ligne} écarté par la revue IA : {verdict.raison}")
        triage.enregistrer()
    v.resultat.tokens += triage.jetons
    v.ia = triage.message
    return triage
