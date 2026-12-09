"""Imports entre fichiers du projet et dépendances circulaires (Python par ast, JavaScript par expressions)."""

from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath
from typing import Optional

RESOLUTION_JS = (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".mts", ".cts", ".svelte", ".vue")

# ---------------------------------------------------------------------------
# Imports et dépendances circulaires
# ---------------------------------------------------------------------------


def module_python(chemin: str) -> str:
    morceaux = chemin[:-3].split("/")
    if morceaux[-1] == "__init__":
        morceaux = morceaux[:-1]
    return ".".join(morceaux)


def _sous_type_checking(arbre: ast.Module) -> set[int]:
    ignores = set()
    for noeud in arbre.body:
        if isinstance(noeud, ast.If) and "TYPE_CHECKING" in ast.unparse(noeud.test):
            for enfant in ast.walk(noeud):
                ignores.add(id(enfant))
    return ignores


def imports_python(chemin: str, texte: str, modules: dict[str, str]) -> list[tuple[str, int]]:
    """(fichier importé, ligne) pour les imports de niveau module vers des fichiers du projet."""
    try:
        arbre = ast.parse(texte)
    except (SyntaxError, ValueError):
        return []
    nom = module_python(chemin)
    paquet = nom if chemin.endswith("__init__.py") else nom.rpartition(".")[0]
    ignores = _sous_type_checking(arbre)
    resultat = []

    def cible(module: str) -> Optional[str]:
        # Le projet peut être lu depuis sa racine ou depuis src/.
        for candidat in (module, f"src.{module}"):
            if candidat in modules:
                return modules[candidat]
        return None

    for noeud in arbre.body:
        for sous in ast.walk(noeud) if isinstance(noeud, (ast.If, ast.Try)) else [noeud]:
            if id(sous) in ignores:
                continue
            if isinstance(sous, ast.Import):
                for alias in sous.names:
                    c = cible(alias.name)
                    if c:
                        resultat.append((c, sous.lineno))
            elif isinstance(sous, ast.ImportFrom):
                if sous.level:
                    base = paquet.split(".") if paquet else []
                    base = base[: len(base) - (sous.level - 1)] if sous.level > 1 else base
                    module = ".".join(base + ([sous.module] if sous.module else []))
                else:
                    module = sous.module or ""
                for alias in sous.names:
                    c = cible(f"{module}.{alias.name}") if module else cible(alias.name)
                    c = c or cible(module)
                    if c:
                        resultat.append((c, sous.lineno))
    return [(c, ligne) for c, ligne in resultat if c != chemin]


IMPORT_JS = re.compile(
    r"""^[ \t]*(?:import|export)\s+(?!type\b)(?:[^'";]*?\bfrom\s*)?['"](?P<a>\.{1,2}/[^'"]+)['"]"""
    r"""|\brequire\(\s*['"](?P<b>\.{1,2}/[^'"]+)['"]\s*\)""",
    re.MULTILINE,
)


def resoudre_js(depuis: str, specificateur: str, fichiers: set[str]) -> Optional[str]:
    base = PurePosixPath(depuis).parent
    brut = PurePosixPath(base, specificateur)
    morceaux: list[str] = []
    for m in brut.parts:
        if m == "..":
            if morceaux:
                morceaux.pop()
        elif m != ".":
            morceaux.append(m)
    chemin = "/".join(morceaux)
    candidats = [chemin] + [chemin + e for e in RESOLUTION_JS] + [f"{chemin}/index{e}" for e in RESOLUTION_JS]
    if chemin.endswith(".js"):  # TypeScript importe souvent « ./x.js » pour ./x.ts
        candidats += [chemin[:-3] + e for e in (".ts", ".tsx", ".mts")]
    return next((c for c in candidats if c in fichiers), None)


def imports_js(chemin: str, texte: str, fichiers: set[str]) -> list[tuple[str, int]]:
    propre_lignes = texte  # les chemins sont dans des chaînes : on lit le texte brut, ligne par ligne
    resultat = []
    for m in IMPORT_JS.finditer(propre_lignes):
        cible = resoudre_js(chemin, m.group("a") or m.group("b"), fichiers)
        if cible and cible != chemin:
            resultat.append((cible, texte.count("\n", 0, m.start()) + 1))
    return resultat


def cycles(graphe: dict[str, list[str]]) -> list[list[str]]:
    """Composantes fortement connexes de plus d'un fichier (algorithme de Tarjan, itératif)."""
    index: dict[str, int] = {}
    bas: dict[str, int] = {}
    pile: list[str] = []
    sur_pile: set[str] = set()
    resultat: list[list[str]] = []
    compteur = 0
    for depart in sorted(graphe):
        if depart in index:
            continue
        travail = [(depart, iter(sorted(graphe.get(depart, []))))]
        index[depart] = bas[depart] = compteur
        compteur += 1
        pile.append(depart)
        sur_pile.add(depart)
        while travail:
            noeud, voisins = travail[-1]
            avance = False
            for v in voisins:
                if v not in index:
                    index[v] = bas[v] = compteur
                    compteur += 1
                    pile.append(v)
                    sur_pile.add(v)
                    travail.append((v, iter(sorted(graphe.get(v, [])))))
                    avance = True
                    break
                if v in sur_pile:
                    bas[noeud] = min(bas[noeud], index[v])
            if avance:
                continue
            travail.pop()
            if travail:
                parent = travail[-1][0]
                bas[parent] = min(bas[parent], bas[noeud])
            if bas[noeud] == index[noeud]:
                composante = []
                while True:
                    x = pile.pop()
                    sur_pile.discard(x)
                    composante.append(x)
                    if x == noeud:
                        break
                if len(composante) > 1:
                    resultat.append(sorted(composante))
    return sorted(resultat)
