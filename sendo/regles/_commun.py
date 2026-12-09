"""Aides communes aux vérifications de Sendo."""

from __future__ import annotations

import ast
import re
from typing import Iterable, Optional

from ikerle.analyse import APPEL_LLM, est_route, texte_entre_parentheses, utilise_llm
from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle

from .. import code
from ..mesures import OPTIONS, est_source, est_test


def pluriel(n: int, mot: str, pluriel_: Optional[str] = None) -> str:
    return f"{n} {mot if n <= 1 else (pluriel_ or mot + 's')}"


def seuil(nom: str) -> float:
    return float(OPTIONS.get().seuils[nom])


def sources(projet: Projet) -> list[Fichier]:
    """Fichiers de code de l'application (hors tests et configuration)."""
    return [f for f in projet.fichiers if est_source(f.chemin)]


def tests(projet: Projet) -> list[Fichier]:
    return [f for f in projet.fichiers if est_test(f.chemin) and f.est_code]


def cibles(projet: Projet) -> list[Fichier]:
    """Sources à juger : toutes, ou seulement les fichiers modifiés avec --changed."""
    seulement = getattr(projet, "seulement", None) if OPTIONS.get().changed else None
    return [f for f in sources(projet) if seulement is None or f.chemin in seulement]


def resumer(
    regle: Regle,
    elements: list[tuple[str, int, str]],
    phrase: str,
    gravite: Optional[Gravite] = None,
    confiance: Optional[Confiance] = None,
    nb: int = 3,
) -> Iterable[Constat]:
    """Un seul constat qui regroupe tous les éléments (chemin, ligne, détail) : la note ne s'effondre pas."""
    if not elements:
        return
    elements = sorted(elements, key=lambda e: (e[0], e[1]))
    exemples = " ; ".join(f"{detail} ({chemin}:{ligne})" if detail else f"{chemin}:{ligne}" for chemin, ligne, detail in elements[:nb])
    suite = f" ; et {len(elements) - nb} de plus" if len(elements) > nb else ""
    premier = elements[0]
    yield regle.constat(premier[0], premier[1], f"{phrase} : {exemples}{suite}", confiance=confiance, gravite=gravite)


def appel_modele(f: Fichier) -> Optional[int]:
    """Ligne du premier vrai appel à un modèle, ou None.

    Un fichier qui ne fait que citer « messages.create » dans une chaîne ou une expression régulière
    (un outil d'analyse, un exemple) n'appelle pas de modèle.
    """
    if not utilise_llm(f):
        return None
    if f.est_python:
        arbre = f.ast
        if arbre is None:
            return None
        for n in ast.walk(arbre):
            if isinstance(n, ast.Call):
                nom = ast.unparse(n.func)
                if APPEL_LLM.search(nom + "(") or (CLIENT_HTTP_PY.search(nom) and POINT_LLM.search(ast.unparse(n))):
                    return n.lineno
        return None
    if f.est_js:
        propre = code.nettoyer_js(f.texte)
        m = APPEL_LLM.search(propre)
        if m:
            return f.ligne_de(m.start())
        for m in re.finditer(r"(?<![\w$.])fetch\s*\(", propre):
            if POINT_LLM.search(texte_entre_parentheses(f.texte, m.end() - 1, 600)):
                return f.ligne_de(m.start())
    return None


# Appel HTTP direct à l'API d'un modèle (Ollama, Anthropic, OpenAI, Gemini).
POINT_LLM = re.compile(r"/api/(chat|generate)\b|/v1/(messages|chat/completions|responses|completions)\b|:generateContent\b")
CLIENT_HTTP_PY = re.compile(r"(^|\.)(post|request|urlopen|Request|stream)$")


SERVEUR = re.compile(r"\bcreateServer\s*\(|\bexpress\s*\(\s*\)|new\s+Hono\s*\(|\b[Ff]astify\s*\(|\bFastAPI\s*\(|\bFlask\s*\(|"
                     r"\b(Bun|Deno)\.serve\s*\(|\bweb\.Application\s*\(|\bStarlette\s*\(")


def est_serveur(f: Fichier) -> bool:
    """Fichier qui répond à des requêtes HTTP : route d'un framework ou serveur créé à la main.

    Les chaînes et les commentaires sont retirés : un outil d'analyse qui cite « createServer( » n'est pas un serveur.
    """
    if not f.est_code:
        return False
    if f.est_python:
        propre = code.sans_chaines_py(f.texte)
        return est_route(Fichier(racine=f.racine, chemin=f.chemin, texte=propre)) or bool(SERVEUR.search(propre))
    # En JavaScript, une route se reconnaît à son chemin entre guillemets (« app.get('/…' ») : lue sur le texte brut.
    return est_route(f) or bool(SERVEUR.search(code.nettoyer_js(f.texte) if f.est_js else f.texte))
