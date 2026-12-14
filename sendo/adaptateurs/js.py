"""Adaptateurs JavaScript et TypeScript : node --test, Vitest, Jest, ESLint, tsc et node --check.

Les outils sont pris dans ``node_modules/.bin`` du projet, jamais via npx (qui peut télécharger).
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from .base import (
    EchecTest, Execution, Journal, Probleme, ResultatTests, binaire_node, derniere_ligne, environnement, lancer, relatif,
)

CONFIGS_ESLINT = (
    "eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", "eslint.config.ts", "eslint.config.mts",
    ".eslintrc", ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json", ".eslintrc.yml", ".eslintrc.yaml",
)
MOTIF_TSC = re.compile(r"^(?P<fichier>.+?)\((?P<ligne>\d+),\d+\): error (?P<code>TS\d+): (?P<message>.*)$", re.M)
SCRIPT_TEST_PAR_DEFAUT = "no test specified"


def lire_package(racine: Path) -> dict:
    try:
        donnees = json.loads((racine / "package.json").read_text(encoding="utf-8"))
        return donnees if isinstance(donnees, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def dependances(package: dict) -> set[str]:
    noms: set[str] = set()
    for cle in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        valeur = package.get(cle)
        if isinstance(valeur, dict):
            noms |= set(valeur)
    return noms


def script_test(package: dict) -> str:
    scripts = package.get("scripts")
    texte = scripts.get("test", "") if isinstance(scripts, dict) else ""
    return "" if SCRIPT_TEST_PAR_DEFAUT in texte else texte


def node_disponible() -> Optional[str]:
    return shutil.which("node")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def lanceur_js(racine: Path, package: dict, utilise_node_test: bool) -> Optional[str]:
    """« vitest », « jest », « tsx --test » ou « node --test » d'après package.json et les fichiers de test."""
    deps, script = dependances(package), script_test(package)
    if "vitest" in deps or "vitest" in script:
        return "vitest"
    if "jest" in deps or re.search(r"\bjest\b", script):
        return "jest"
    # TypeScript lancé par tsx (imports « .js » vers des fichiers « .ts ») : node --test seul ne sait pas les résoudre.
    if re.search(r"\btsx\b.*--test\b", script):
        return "tsx --test"
    if re.search(r"\bnode\b.*--test\b", script) or utilise_node_test:
        return "node --test"
    return None


def lancer_tests(racine: Path, package: dict, lanceur: str, journal: Journal, delai: float) -> ResultatTests:
    if lanceur in ("node --test", "tsx --test"):
        return _node_test(racine, package, journal, delai, lanceur)
    return _vitest_ou_jest(racine, lanceur, journal, delai)


def _commande_node_test(package: dict, programme: str = "node") -> list[str]:
    """Reprend le script « test » du projet s'il est une simple commande « node --test » (ou « tsx --test »),
    sinon la commande nue."""
    script = script_test(package)
    try:
        morceaux = shlex.split(script) if script else []
    except ValueError:
        morceaux = []
    if morceaux and morceaux[0] == programme and "--test" in morceaux and not any(m in {"&&", "||", ";", "|"} for m in morceaux):
        return morceaux
    return [programme, "--test"]


def _node_test(racine: Path, package: dict, journal: Journal, delai: float, lanceur: str = "node --test") -> ResultatTests:
    resultat = ResultatTests(lanceur=lanceur)
    programme = lanceur.split()[0]
    if node_disponible() is None:
        resultat.erreur = "Node.js est introuvable"
        return resultat
    # tsx transmet à node les options de test et de couverture ; il est pris dans le projet, jamais via npx.
    executable = node_disponible() if programme == "node" else binaire_node(racine, programme)
    if executable is None:
        resultat.erreur = f"{programme} est déclaré dans le script de test mais pas installé dans node_modules (lance « npm install »)"
        return resultat
    base = _commande_node_test(package, programme)
    with tempfile.TemporaryDirectory(prefix="sendo-node-") as tmp:
        lcov = Path(tmp) / "lcov.info"
        # node [options] --test [fichiers] : les reporters se placent avant les fichiers.
        reste = [m for m in base[1:] if m != "--test"]
        options = [m for m in reste if m.startswith("-")]
        fichiers = [m for m in reste if not m.startswith("-")]
        commande = [executable, *options, "--test", "--experimental-test-coverage",
                    "--test-reporter=tap", "--test-reporter-destination=stdout",
                    "--test-reporter=lcov", f"--test-reporter-destination={lcov}", *fichiers]
        ex = lancer(lanceur, commande, racine, journal, delai)
        if ex.delai_depasse:
            resultat.erreur = f"les tests ont dépassé le délai de {delai:.0f} s"
            return resultat
        _lire_tap(racine, ex.sortie, resultat)
        if resultat.total == 0 and ex.code not in (0, None):
            resultat.erreur = f"{lanceur} n'a pas pu lancer les tests : " + derniere_ligne(ex.erreurs or ex.sortie)
        if lcov.is_file():
            resultat.couverture = lire_lcov(racine, lcov.read_text(encoding="utf-8", errors="replace"))
            resultat.source_couverture = "couverture intégrée à Node"
    return resultat


def _lire_tap(racine: Path, sortie: str, resultat: ResultatTests) -> None:
    m = re.search(r"^# tests (\d+)", sortie, re.M)
    resultat.total = int(m.group(1)) if m else 0
    lignes = sortie.splitlines()
    for i, ligne in enumerate(lignes):
        echec = re.match(r"^(\s*)not ok \d+ - (.*)$", ligne)
        if not echec:
            continue
        retrait = len(echec.group(1))
        bloc: list[str] = []
        for suite in lignes[i + 1:]:
            if re.match(r"^\s*(not )?ok \d+ ", suite) and len(suite) - len(suite.lstrip()) <= retrait:
                break
            bloc.append(suite)
        texte = "\n".join(bloc)
        if "subtestsFailed" in texte:
            continue  # une suite dont un test enfant échoue : l'enfant est déjà compté
        chemin, num = "", 0
        loc = re.search(r"location: '(?P<f>.+?):(?P<l>\d+):\d+'", texte)
        if loc:
            chemin, num = relatif(racine, loc.group("f").removeprefix("file://")) or "", int(loc.group("l"))
        err = re.search(r"error: \|?-?\s*\n?\s*(?P<e>.+)", texte)
        message = err.group("e").strip().strip("'") if err else ""
        resultat.echecs.append(EchecTest(echec.group(2).strip(), chemin, num, message[:160]))


def lire_lcov(racine: Path, texte: str) -> dict[str, tuple[int, int]]:
    couverture: dict[str, tuple[int, int]] = {}
    fichier, lh, lf = None, 0, 0
    for ligne in texte.splitlines():
        if ligne.startswith("SF:"):
            fichier, lh, lf = relatif(racine, ligne[3:].strip()), 0, 0
        elif ligne.startswith("LH:"):
            lh = int(ligne[3:] or 0)
        elif ligne.startswith("LF:"):
            lf = int(ligne[3:] or 0)
        elif ligne.strip() == "end_of_record":
            if fichier:
                couverture[fichier] = (lh, lf)
            fichier = None
    return couverture


def _vitest_ou_jest(racine: Path, lanceur: str, journal: Journal, delai: float) -> ResultatTests:
    resultat = ResultatTests(lanceur=lanceur)
    binaire = binaire_node(racine, lanceur)
    if binaire is None:
        resultat.erreur = f"{lanceur} est déclaré mais pas installé dans node_modules (lance « npm install »)"
        return resultat
    with tempfile.TemporaryDirectory(prefix=f"sendo-{lanceur}-") as tmp:
        rapport, couv = Path(tmp) / "resultats.json", Path(tmp) / "couverture"
        if lanceur == "vitest":
            avec_couverture = any((racine / "node_modules" / "@vitest" / p).is_dir() for p in ("coverage-v8", "coverage-istanbul"))
            commande = [binaire, "run", "--reporter=json", f"--outputFile={rapport}"]
            if avec_couverture:
                commande += ["--coverage.enabled=true", "--coverage.reporter=json-summary", f"--coverage.reportsDirectory={couv}"]
            else:
                journal.absent("S03", "couverture Vitest", "le module de couverture de Vitest n'est pas installé",
                               "npm i -D @vitest/coverage-v8")
        else:
            avec_couverture = True
            commande = [binaire, "--json", f"--outputFile={rapport}", "--coverage", "--coverageReporters=json-summary",
                        f"--coverageDirectory={couv}"]
        ex = lancer(lanceur, commande, racine, journal, delai)
        if ex.delai_depasse:
            resultat.erreur = f"les tests ont dépassé le délai de {delai:.0f} s"
            return resultat
        try:
            donnees = json.loads(rapport.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            resultat.erreur = f"{lanceur} n'a produit aucun résultat : " + derniere_ligne(ex.erreurs or ex.sortie)
            return resultat
        resultat.total = int(donnees.get("numTotalTests", 0))
        for fichier in donnees.get("testResults", []):
            chemin = relatif(racine, fichier.get("name", "")) or ""
            assertions = fichier.get("assertionResults", [])
            for a in assertions:
                if a.get("status") == "failed":
                    message = (a.get("failureMessages") or [""])[0].strip().splitlines()
                    ligne = int((a.get("location") or {}).get("line") or 0)
                    resultat.echecs.append(EchecTest(a.get("fullName") or a.get("title", "?"), chemin, ligne, message[0][:160] if message else ""))
            if fichier.get("status") == "failed" and not any(a.get("status") == "failed" for a in assertions):
                message = (fichier.get("message") or "le fichier de test ne se charge pas").strip().splitlines()
                resultat.echecs.append(EchecTest(chemin or "?", chemin, 1, message[0][:160] if message else ""))
        resume = couv / "coverage-summary.json"
        if avec_couverture and resume.is_file():
            try:
                cov = json.loads(resume.read_text(encoding="utf-8"))
                resultat.couverture = {
                    rel: (int(v["lines"]["covered"]), int(v["lines"]["total"]))
                    for k, v in cov.items() if k != "total" and (rel := relatif(racine, k))
                }
                resultat.source_couverture = f"couverture {lanceur}"
            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
                pass
    return resultat


def lignes_de_code_js(texte: str) -> int:
    """Estimation pour un fichier jamais chargé par les tests : lignes non vides hors commentaires."""
    n, dans_bloc = 0, False
    for ligne in texte.splitlines():
        s = ligne.strip()
        if dans_bloc:
            if "*/" in s:
                dans_bloc = False
            continue
        if not s or s.startswith("//"):
            continue
        if s.startswith("/*"):
            dans_bloc = "*/" not in s
            continue
        n += 1
    return n


# ---------------------------------------------------------------------------
# Linter : ESLint, ou node --check
# ---------------------------------------------------------------------------


def eslint_configure(racine: Path, package: dict) -> bool:
    return any((racine / nom).is_file() for nom in CONFIGS_ESLINT) or "eslintConfig" in package


def lancer_eslint(racine: Path, journal: Journal, delai: float, fichiers: Optional[list[str]] = None) -> Optional[list[Probleme]]:
    binaire = binaire_node(racine, "eslint")
    if binaire is None:
        return None
    ex = lancer("ESLint", [binaire, "-f", "json", "--no-error-on-unmatched-pattern", *(fichiers or ["."])], racine, journal, delai)
    try:
        donnees = json.loads(ex.sortie or "[]")
    except json.JSONDecodeError:
        journal.notes.append("ESLint n'a pas répondu en JSON : " + derniere_ligne(ex.erreurs or ex.sortie))
        return []
    problemes = []
    for fichier in donnees:
        rel = relatif(racine, fichier.get("filePath", ""))
        for m in fichier.get("messages", []):
            if rel and m.get("severity") == 2:
                problemes.append(Probleme(rel, int(m.get("line") or 1), m.get("ruleId") or "syntaxe", m.get("message", ""), "ESLint"))
    return problemes


def verifier_syntaxe(racine: Path, fichiers: list[str], journal: Journal, delai: float) -> Optional[list[Probleme]]:
    """Sans ESLint : ``node --check`` sur chaque fichier JavaScript (erreurs de syntaxe seulement)."""
    node = node_disponible()
    if node is None or not fichiers:
        return None if node is None else []

    def verifier(rel: str) -> Optional[Probleme]:
        try:
            r = subprocess.run([node, "--check", rel], cwd=racine, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=delai, env=environnement(), stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode == 0:
            return None
        m = re.search(rf"{re.escape(Path(rel).name)}:(\d+)", r.stderr)
        message = next((s for s in r.stderr.splitlines() if "Error" in s), "erreur de syntaxe").strip()
        return Probleme(rel, int(m.group(1)) if m else 1, "syntaxe", message[:160], "node --check")

    debut = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        problemes = [p for p in pool.map(verifier, fichiers) if p]
    journal.executions.append(Execution("node --check", ["node", "--check", f"({len(fichiers)} fichiers)"], 0, time.perf_counter() - debut))
    return problemes


# ---------------------------------------------------------------------------
# Typage : tsc
# ---------------------------------------------------------------------------


def lancer_tsc(racine: Path, journal: Journal, delai: float) -> Optional[list[Probleme]]:
    binaire = binaire_node(racine, "tsc")
    if binaire is None:
        return None
    ex = lancer("tsc", [binaire, "--noEmit", "-p", "tsconfig.json", "--pretty", "false"], racine, journal, delai)
    problemes = []
    for m in MOTIF_TSC.finditer(ex.sortie):
        rel = relatif(racine, m.group("fichier").strip())
        if rel:
            problemes.append(Probleme(rel, int(m.group("ligne")), m.group("code"), m.group("message").strip(), "tsc"))
    return problemes
