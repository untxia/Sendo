"""Projets rangés en sous-dossiers (server/, apps/api/) : où lancer chaque outil, et à quel chemin ramener ses résultats."""

from __future__ import annotations

from pathlib import Path

from .adaptateurs import js
from .adaptateurs.base import Journal, Probleme, ResultatTests

# Réglages Python qui fixent le dossier d'où lancer pytest ; requirements.txt seul ne suffit pas.
REGLAGES_PYTHON = ("pyproject.toml", "setup.py", "setup.cfg", "pytest.ini", "tox.ini")


def dans(dossier: str, chemins: list[str]) -> list[str]:
    """Les chemins situés sous ce dossier ("" : tous)."""
    return [c for c in chemins if not dossier or c.startswith(dossier + "/")]


def prefixer(dossier: str, chemin: str) -> str:
    return f"{dossier}/{chemin}" if dossier and chemin else chemin


def dossiers_js(racine: Path, chemins: list[str], package: dict) -> list[str]:
    """Dossiers d'où lancer les outils JavaScript : la racine si elle a son lanceur, sinon chaque package.json."""
    if js.lanceur_js(racine, package, False):
        return [""]
    dossiers = {c.rpartition("/")[0] for c in chemins if c.rsplit("/", 1)[-1] == "package.json"}
    return sorted(dossiers) or [""]


def dossiers_tests_python(chemins: list[str], tests: list[str]) -> list[str]:
    """Dossiers d'où lancer les tests Python ; la racine si elle a ses réglages ou si un test n'est dans aucun sous-projet."""
    reglages = {c.rpartition("/")[0] for c in chemins if c.rsplit("/", 1)[-1] in REGLAGES_PYTHON}
    if "" in reglages:
        return [""]
    dossiers = set()
    for test in tests:
        parents = [d for d in reglages if test.startswith(d + "/")]
        if not parents:
            return [""]
        dossiers.add(max(parents, key=len))
    return sorted(dossiers) or [""]


def situer(journal: Journal, suite: ResultatTests, dossier: str, deja: int) -> ResultatTests:
    """Ramène une suite lancée dans un sous-dossier aux chemins du projet, et la nomme « vitest (server) »."""
    if not dossier:
        return suite
    nom = f"{suite.lanceur} ({dossier})"
    for execution in journal.executions[deja:]:
        execution.outil = execution.outil.replace(suite.lanceur, nom, 1)
    suite.lanceur = nom
    for echec in suite.echecs:
        echec.chemin = prefixer(dossier, echec.chemin)
    if suite.couverture is not None:
        suite.couverture = {prefixer(dossier, c): v for c, v in suite.couverture.items()}
    return suite


def situer_problemes(dossier: str, problemes: list[Probleme]) -> list[Probleme]:
    for p in problemes:
        p.chemin = prefixer(dossier, p.chemin)
    return problemes


def tsconfigs(racine: Path, dossiers: list[str]) -> list[str]:
    if (racine / "tsconfig.json").is_file():
        return ["tsconfig.json"]
    return [c for d in dossiers if (racine / (c := prefixer(d, "tsconfig.json"))).is_file()]
