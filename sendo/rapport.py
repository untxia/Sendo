"""Rapports de Sendo : court (une ligne par problème), Markdown et JSON.

Ils reprennent ceux d'Ikerle (même format JSON pour Zaindari et Froga) et ajoutent les trois notes.
"""

from __future__ import annotations

import json
from typing import Optional

from ikerle import rapport as rapport_ikerle

from .couts import DATE_TARIFS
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


def lignes_couts(v: Verification, nb: int = 8) -> list[str]:
    """Coût par requête de chaque appel au modèle, le plus cher d'abord."""
    if not v.couts:
        return []
    tries = sorted(v.couts, key=lambda c: (-(c.cout_max or 0), c.chemin, c.ligne))
    lignes = [f"Coût par requête (estimation, tarifs du {DATE_TARIFS}) :"] + [f"  {c.en_mots()}" for c in tries[:nb]]
    if len(tries) > nb:
        lignes.append(f"  et {len(tries) - nb} appel{'s' if len(tries) - nb > 1 else ''} de plus (rapport JSON)")
    return lignes


def court(v: Verification) -> str:
    r = v.resultat
    notes = " · ".join(_note(p, n) for p, n in v.notes.items())
    lignes = [f"Sendo · {notes} · {rapport_ikerle.compte_en_mots(r)} · {r.nb_fichiers} fichiers · {r.tokens} token · {r.duree:.1f} s"]
    outils = outils_lances(v)
    if outils:
        lignes.append("Outils : " + " · ".join(outils))
    if v.ia:
        lignes.append("IA : " + v.ia)
    lignes += lignes_couts(v)
    lignes += [rapport_ikerle.ligne_courte(c) for c in r.ouverts]
    lignes += rapport_ikerle.lignes_de_fin(r)
    lignes += [f"~ {n}" for n in v.journal.notes + v.revue]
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
    if v.couts:
        lignes += ["", "## Coût par requête", "", f"Estimation sans appel au modèle : 4 caractères par jeton pour le texte fixe, "
                   f"sortie maximale demandée, tarifs Anthropic du {DATE_TARIFS} (autres tarifs : clé « tarifs » de .sendo.json).", "",
                   "| Appel | Modèle | Jetons fixes en entrée | Contenu variable | Sortie maximale | Coût maximal hors contenu variable |",
                   "| --- | --- | --- | --- | --- | --- |"]
        for c in sorted(v.couts, key=lambda c: (c.chemin, c.ligne)):
            cout = "0 $ (local)" if c.local else ("tarif inconnu" if c.cout_max is None else f"{c.cout_max:.4f} $")
            variable = ("oui" + (f", plafond {c.plafond_entree}" if c.plafond_entree else "")) if c.variable else "non"
            lignes.append(f"| `{c.chemin}:{c.ligne}` | {c.modele or '?'} ({c.fournisseur}) | {c.entree_fixe} | {variable} | "
                          f"{c.sortie_max or 'sans plafond'} | {cout} |")
    if v.ia:
        lignes += ["", "## Revue IA", "", v.ia] + ([""] + [f"- {n}" for n in v.revue] if v.revue else [])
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
    donnees["couts"] = [c.en_json() for c in v.couts]
    donnees["revue_ia"] = {"bilan": v.ia, "cas": v.revue} if v.ia else None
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
