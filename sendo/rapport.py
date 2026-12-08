"""Rapports de Sendo : court (une ligne par problème), Markdown et JSON.

Ils reprennent ceux d'Ikerle (même format JSON pour Zaindari et Froga) et ajoutent les trois notes.
"""

from __future__ import annotations

import json
from typing import Optional

from ikerle import rapport as rapport_ikerle

from .verification import PHASES_PROMESSES, Verification

NOMS = {"solide": "Solide", "modifiable": "Modifiable", "scalable": "Scalable"}


def _note(promesse: str, note: Optional[int]) -> str:
    return f"{NOMS[promesse]} {note}/100" if note is not None else f"{NOMS[promesse]} : phase {PHASES_PROMESSES[promesse]}"


def taux_couverture(v: Verification) -> Optional[float]:
    m = v.mesures
    if not m or not m.couverture_mesuree:
        return None
    total = sum(t for _, t in m.couverture.values())
    return 100 * sum(c for c, _ in m.couverture.values()) / total if total else None


def outils_lances(v: Verification) -> list[str]:
    """Ce que Sendo a lancé, en clair : « node --test (30 tests, 0 en échec) », « ruff (0,4 s) »…"""
    morceaux = []
    m = v.mesures
    suites = {s.lanceur: s for s in m.suites} if m else {}
    for ex in v.journal.executions:
        cle = next((nom for nom in suites if ex.outil.startswith(nom)), None)
        if cle:
            s = suites[cle]
            etat = s.erreur[:60] if s.erreur else f"{s.total} test{'s' if s.total > 1 else ''}, {s.nb_echecs} en échec"
            morceaux.append(f"{ex.outil} ({etat}, {ex.duree:.1f} s)")
        elif ex.outil not in {"coverage.py json"}:
            morceaux.append(ex.resume)
    taux = taux_couverture(v)
    if taux is not None and m:
        source = next((s.source_couverture for s in m.suites if s.source_couverture), "")
        morceaux.append(f"couverture {taux:.0f} % · {source}")
    return morceaux


def court(v: Verification) -> str:
    r = v.resultat
    notes = " · ".join(_note(p, n) for p, n in v.notes.items())
    lignes = [f"Sendo · {notes} · {rapport_ikerle.compte_en_mots(r)} · {r.nb_fichiers} fichiers · {r.tokens} token · {r.duree:.1f} s"]
    outils = outils_lances(v)
    if outils:
        lignes.append("Outils : " + " · ".join(outils))
    lignes += [rapport_ikerle.ligne_courte(c) for c in r.ouverts]
    lignes += rapport_ikerle.lignes_de_fin(r)
    lignes += [f"~ {n}" for n in v.journal.notes]
    return "\n".join(lignes)


def markdown(v: Verification) -> str:
    texte = rapport_ikerle.markdown(v.resultat)
    entete = [f"**Note globale : {v.note_globale}/100** (la plus faible des promesses mesurées ; objectif 80 avant une mise en ligne)", "",
              "| Promesse | Note |", "| --- | --- |"]
    for promesse, note in v.notes.items():
        entete.append(f"| {NOMS[promesse]} | {f'{note}/100' if note is not None else f'arrive en phase {PHASES_PROMESSES[promesse]}'} |")
    outils = outils_lances(v)
    if outils:
        entete += ["", "Outils lancés : " + " · ".join(outils)]
    lignes = texte.splitlines()
    for i, ligne in enumerate(lignes):
        if ligne.startswith("**Score :"):
            details = ligne.split(") · ", 1)[1] if ") · " in ligne else ""
            lignes[i:i + 1] = entete + (["", details] if details else [])
            break
    if v.journal.notes:
        lignes += ["", "## Notes de mesure", ""] + [f"- {n}" for n in v.journal.notes]
    return "\n".join(lignes) + "\n"


def en_json(v: Verification) -> dict:
    """Même format qu'Ikerle (lu par Zaindari et Froga), plus les notes et les outils lancés."""
    donnees = rapport_ikerle.en_json(v.resultat)
    donnees["score"] = v.note_globale
    donnees["notes"] = v.notes
    taux = taux_couverture(v)
    donnees["couverture"] = round(taux, 1) if taux is not None else None
    donnees["outils"] = [
        {"outil": ex.outil, "duree_s": round(ex.duree, 3), "code": ex.code, "delai_depasse": ex.delai_depasse}
        for ex in v.journal.executions
    ]
    donnees["non_mesure"] = [
        {"verification": a.verification, "outil": a.outil, "raison": a.raison, "installation": a.installation}
        for a in v.journal.absents
    ]
    return donnees


def rendre(v: Verification, format_: str) -> str:
    if format_ == "court":
        return court(v)
    if format_ == "markdown":
        return markdown(v)
    if format_ == "json":
        return json.dumps(en_json(v), ensure_ascii=False, indent=2)
    raise ValueError(f"format inconnu : {format_} (court, markdown ou json)")
