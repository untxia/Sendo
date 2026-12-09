"""C. Scalable, coût des appels aux modèles : C10 (phase 3), et le coût par requête affiché dans le rapport."""

from __future__ import annotations

import ast
import re
from typing import Iterable, Optional

from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle

from .. import code, couts
from ..mesures import OPTIONS
from . import _exemples as _ex
from ._commun import cibles, pluriel, resumer, sources
from .agents import fonctions_qui_appellent


# ---------------------------------------------------------------------------
# C10 · Coût IA par requête qui grossit avec l'usage
# ---------------------------------------------------------------------------

LECTURE_TOUT_JS = re.compile(r"(?:const|let|var)\s+(\w+)\s*=([^;]*?)\.(all|findMany)\s*\(", re.S)
COUPE = r"\.\s*slice\s*\(\s*0\s*,|\[\s*:\s*\w+\s*\]|\.\s*(take|limit)\s*\("


def _donnees_dans_prompt(f: Fichier) -> Optional[tuple[int, str]]:
    """Résultat complet d'une requête (sans LIMIT) envoyé au modèle : (ligne, nom), ou None."""
    lignes = couts.appels_modele(f)
    if not lignes:
        return None
    locales = fonctions_qui_appellent(f)
    if f.est_js:
        propre = code.nettoyer_js(f.texte)
        lus = {m.group(1): m for m in LECTURE_TOUT_JS.finditer(f.texte)
               if not re.search(r"\bLIMIT\b|\btake\b", m.group(2) + f.texte[m.end():m.end() + 200], re.I)}
        sites = [couts.texte_appel(f, x) for x in lignes]
        for nom in locales:
            for m in re.finditer(rf"(?<![\w$.]){re.escape(nom)}\s*\(", propre):
                if not re.match(r"\s*(async\s+)?function\b", f.lignes[f.ligne_de(m.start()) - 1].strip()):
                    sites.append(f.texte[m.start():m.start() + 1500])
        for nom, m in lus.items():
            if any(re.search(rf"\b{re.escape(nom)}\b(?!\s*{COUPE})", s) for s in sites):
                return f.ligne_de(m.start()), nom
        return None
    if f.est_python and f.ast is not None:
        lus: dict[str, int] = {}
        for n in ast.walk(f.ast):
            if (isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
                    and n.value.func.attr in {"fetchall", "all"} and "LIMIT" not in ast.unparse(n.value).upper()):
                lus.update({t.id: n.lineno for t in n.targets if isinstance(t, ast.Name)})
        for _ in range(3):  # ce qui est construit à partir d'un résultat complet l'est aussi (« catalogue = …produits… »)
            for n in ast.walk(f.ast):
                if isinstance(n, ast.Assign) and not any(isinstance(x, ast.Subscript) for x in ast.walk(n.value)):
                    sources_ = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)} & set(lus)
                    for t in n.targets:
                        if sources_ and isinstance(t, ast.Name) and t.id not in lus:
                            lus[t.id] = lus[min(sources_)]
        for n in ast.walk(f.ast):
            if isinstance(n, ast.Call) and (n.lineno in lignes or ast.unparse(n.func) in locales):
                noms = {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
                coupes = {x.value.id for x in ast.walk(n) if isinstance(x, ast.Subscript) and isinstance(x.value, ast.Name)}
                for nom in sorted(noms & set(lus) - coupes):
                    return lus[nom], nom
    return None


def detecter_c10(projet: Projet) -> Iterable[Constat]:
    options = OPTIONS.get()
    options.couts = [couts.estimer(f, ligne, projet) for f in sources(projet) for ligne in couts.appels_modele(f)]
    elements = []
    for f in cibles(projet):
        trouve = _donnees_dans_prompt(f)
        if trouve:
            elements.append((f.chemin, trouve[0], f"« {trouve[1]} » (lu sans limite) part dans le prompt"))
    yield from resumer(C10, elements, f"{pluriel(len(elements), 'prompt')} qui grossi{'ssent' if len(elements) > 1 else 't'} avec les "
                       "données : le coût par requête suit la taille de la base", confiance=Confiance.A_VERIFIER)


CONSEIL = '''"""Conseil d'achat à partir du catalogue."""

import os

import anthropic
import psycopg

client = anthropic.Anthropic()
MODELE = os.environ.get("MODELE", "claude-haiku-5-5")


def conseiller(base: psycopg.Connection, besoin: str) -> str:
    """Produits du catalogue adaptés au besoin."""
    produits = base.execute("SELECT nom, prix FROM produits WHERE disponible{filtre}"{valeurs}).fetchall()
    catalogue = "\\n".join(f"{{nom}} : {{prix}} €" for nom, prix in produits)
    rep = client.messages.create(model=MODELE, max_tokens=400,
                                 messages=[{{"role": "user", "content": f"Catalogue :\\n{{catalogue}}\\n\\nBesoin : {{besoin}}"}}])
    return rep.content[0].text


if __name__ == "__main__":
    with psycopg.connect() as connexion:
        print(conseiller(connexion, "chaise de bureau"))
'''

C10 = Regle(
    id="C10", titre="Coût IA par requête qui grossit avec l'usage (tokens estimés par appel)", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="résultat complet d'une requête en base (.all(), fetchall, findMany, sans LIMIT ni découpage) passé à un appel au modèle ; "
          "le rapport affiche aussi le coût estimé de chaque appel (jetons fixes, sortie maximale, tarif du modèle)",
    conditions="fichiers qui appellent un modèle ; tarifs Anthropic du 3 novembre 2026, autres modèles dans .sendo.json (tarifs)",
    correctif="limiter le contexte envoyé (recherche ciblée, LIMIT, résumé)",
    exemple_vulnerable=_ex.projet({"conseil.py": CONSEIL.format(filtre="", valeurs="")}),
    exemple_sain=_ex.projet({"conseil.py": CONSEIL.format(filtre=" AND nom ILIKE %s LIMIT 30", valeurs=', (f"%{besoin}%",)')}),
    detecter=detecter_c10, portee="projet", phase=3,
)


ACTIVES = [C10]
