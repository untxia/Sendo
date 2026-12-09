"""S. Solide, livraison : S09 dépendances verrouillées, S10 intégration continue (phase 2)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

from ikerle.modeles import Confiance, Constat, Gravite, Projet, Regle

from .. import code
from ..mesures import est_test
from . import _exemples as _ex
from ._commun import resumer


# ---------------------------------------------------------------------------
# S09 · Fichier de verrouillage absent ou désynchronisé
# ---------------------------------------------------------------------------

VERROUS_JS = ("package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock")


def _verrou_npm(racine: Path, paquet: dict) -> list[tuple[str, int, str]]:
    try:
        verrou = json.loads((racine / "package-lock.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [("package-lock.json", 1, "package-lock.json illisible")]
    racine_verrou = (verrou.get("packages") or {}).get("") if isinstance(verrou.get("packages"), dict) else None
    if not isinstance(racine_verrou, dict):
        return []  # ancien format (lockfileVersion 1) : on ne compare pas
    ecarts = []
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        voulu = paquet.get(section) or {}
        verrouille = racine_verrou.get(section) or {}
        if not isinstance(voulu, dict) or not isinstance(verrouille, dict):
            continue
        for nom, version in voulu.items():
            if verrouille.get(nom) != version:
                ecarts.append(nom)
        ecarts += [nom for nom in verrouille if nom not in voulu]
    if not ecarts:
        return []
    return [("package-lock.json", 1, f"désynchronisé de package.json : {', '.join(sorted(set(ecarts))[:5])} (npm install)")]


def detecter_s09(projet: Projet) -> Iterable[Constat]:
    racine = projet.racine
    elements: list[tuple[str, int, str]] = []
    paquet_f = racine / "package.json"
    if paquet_f.is_file():
        try:
            paquet = json.loads(paquet_f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            paquet = {}
        a_des_deps = any(isinstance(paquet.get(s), dict) and paquet.get(s) for s in ("dependencies", "devDependencies"))
        if a_des_deps:
            if not any((racine / v).is_file() for v in VERROUS_JS):
                elements.append(("package.json", 1, "aucun fichier de verrouillage (package-lock.json, pnpm-lock.yaml, yarn.lock)"))
            elif (racine / "package-lock.json").is_file():
                elements += _verrou_npm(racine, paquet)
    pyproject = racine / "pyproject.toml"
    if pyproject.is_file():
        texte = pyproject.read_text(encoding="utf-8", errors="replace")
        if "[tool.poetry.dependencies]" in texte and not (racine / "poetry.lock").is_file():
            elements.append(("pyproject.toml", 1, "projet Poetry sans poetry.lock"))
        if "[tool.uv]" in texte and not (racine / "uv.lock").is_file():
            elements.append(("pyproject.toml", 1, "projet uv sans uv.lock"))
    if (racine / "Pipfile").is_file() and not (racine / "Pipfile.lock").is_file():
        elements.append(("Pipfile", 1, "Pipfile sans Pipfile.lock"))
    yield from resumer(S09, elements, "dépendances non verrouillées", confiance=Confiance.SURE)


PAQUET = '{\n  "name": "calcul",\n  "private": true,\n  "dependencies": {\n    "left-pad": "^1.3.0"\n  }\n}\n'
VERROU = ('{\n  "name": "calcul",\n  "lockfileVersion": 3,\n  "requires": true,\n  "packages": {\n    "": {\n      "name": "calcul",\n'
          '      "dependencies": {\n        "left-pad": "^1.3.0"\n      }\n    },\n    "node_modules/left-pad": {\n'
          '      "version": "1.3.0",\n      "resolved": "https://registry.npmjs.org/left-pad/-/left-pad-1.3.0.tgz",\n'
          '      "license": "WTFPL"\n    }\n  }\n}\n')
INDEX = "const leftPad = require('left-pad');\n\nconsole.log(leftPad('5', 3, '0'));\n"

S09 = Regle(
    id="S09", titre="Fichier de verrouillage des dépendances absent ou désynchronisé", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="package.json avec dépendances sans package-lock.json, pnpm-lock.yaml ni yarn.lock ; package-lock.json qui ne suit plus "
          "package.json ; Poetry, uv ou Pipfile sans leur fichier de verrouillage",
    conditions="projets qui déclarent des dépendances",
    correctif="régénérer et versionner le fichier de verrouillage (npm install, poetry lock, uv lock)",
    exemple_vulnerable=_ex.projet({"package.json": PAQUET, "index.js": INDEX}),
    exemple_sain=_ex.projet({"package.json": PAQUET, "package-lock.json": VERROU, "index.js": INDEX}),
    detecter=detecter_s09, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# S10 · Aucune intégration continue qui lance les tests
# ---------------------------------------------------------------------------

COMMANDE_TESTS = re.compile(r"\b(pytest|unittest|tox|nox|vitest|jest|mocha|playwright\s+test|node\s+--test|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test"
                            r"|make\s+test|go\s+test|cargo\s+test|manage\.py\s+test|python\s+-m\s+\w+\s+(?:test|verifie))\b")
DECLENCHEURS = re.compile(r"\b(push|pull_request|pull_request_target|merge_group)\b")
AUTRES_CI = (".gitlab-ci.yml", ".circleci/config.yml", "azure-pipelines.yml", "bitbucket-pipelines.yml", ".woodpecker.yml",
             "Jenkinsfile", ".travis.yml", ".drone.yml")


def integrations_continues(racine: Path) -> list[tuple[str, bool]]:
    """(fichier, lance les tests à chaque push ou PR ?) pour chaque configuration de CI trouvée."""
    resultat = []
    dossier = racine / ".github" / "workflows"
    if dossier.is_dir():
        for f in sorted(list(dossier.glob("*.yml")) + list(dossier.glob("*.yaml"))):
            texte = f.read_text(encoding="utf-8", errors="replace")
            bloc_on = re.search(r"^['\"]?on['\"]?\s*:(.*?)(?=^\S)", texte + "\nfin:", re.MULTILINE | re.DOTALL)
            declenche = bool(bloc_on and DECLENCHEURS.search(bloc_on.group(1)))
            resultat.append((f.relative_to(racine).as_posix(), declenche and bool(COMMANDE_TESTS.search(texte))))
    for nom in AUTRES_CI:
        chemin = racine / nom
        if chemin.is_file():
            resultat.append((nom, bool(COMMANDE_TESTS.search(chemin.read_text(encoding="utf-8", errors="replace")))))
    return resultat


def detecter_s10(projet: Projet) -> Iterable[Constat]:
    if not any(est_test(c) and c.endswith((".py", *code.EXTENSIONS_JS)) for c in projet.tous_les_chemins):
        return
    ci = integrations_continues(projet.racine)
    if any(ok for _, ok in ci):
        return
    if ci:
        message = f"{', '.join(c for c, _ in ci)} ne lance pas les tests à chaque push ou pull request"
        chemin = ci[0][0]
    else:
        message = "aucune intégration continue : les tests ne tournent que si quelqu'un pense à les lancer"
        chemin = mesurer_manifeste(projet)
    yield S10.constat(chemin, 1, message, confiance=Confiance.SURE)


def mesurer_manifeste(projet: Projet) -> str:
    for nom in ("package.json", "pyproject.toml", "setup.py", "requirements.txt", "README.md"):
        if (projet.racine / nom).is_file():
            return nom
    return "."


S10 = Regle(
    id="S10", titre="Aucune intégration continue qui lance les tests à chaque push", gravite=Gravite.ELEVEE, owasp=(), methode="R",
    motif="workflow GitHub Actions (ou GitLab CI, CircleCI…) déclenché par push ou pull_request qui lance pytest, unittest, npm test…",
    conditions="le projet a des tests",
    correctif="ajouter un workflow .github/workflows/tests.yml qui lance les tests",
    exemple_vulnerable=_ex.projet(retirer=(".github/workflows/tests.yml",)),
    exemple_sain=_ex.projet(),
    detecter=detecter_s10, portee="projet", phase=2,
)


ACTIVES = [S09, S10]
