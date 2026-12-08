"""Adaptateurs Python : pytest (ou unittest), couverture, ruff, mypy, et un linter de secours.

Chaque outil est lancé seulement s'il est installé ; sinon Sendo note la commande d'installation.
"""

from __future__ import annotations

import ast
import configparser
import json
import re
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable, Optional

from .base import (
    EchecTest, Journal, Probleme, ResultatTests, commande_python, derniere_ligne, lancer, module_python_disponible,
    python_du_projet, relatif,
)

TRACEUR = Path(__file__).with_name("_traceur.py")
MOTIF_UNITTEST_ECHEC = re.compile(r"^(FAIL|ERROR): (?P<nom>\S+) \((?P<classe>[^)]+)\)", re.M)
MOTIF_TRACE = re.compile(r'File "(?P<fichier>[^"]+)", line (?P<ligne>\d+)')
MOTIF_RAN = re.compile(r"^Ran (\d+) tests?", re.M)
MOTIF_MYPY = re.compile(r"^(?P<fichier>[^:\n]+):(?P<ligne>\d+):(?:\d+:)? error: (?P<message>.*?)(?:\s+\[(?P<code>[\w-]+)\])?$", re.M)


# ---------------------------------------------------------------------------
# Tests et couverture
# ---------------------------------------------------------------------------


def lanceur_de_tests(racine: Path, force: Optional[str] = None) -> str:
    """« pytest » si pytest est installé (ou imposé), sinon « unittest » (bibliothèque standard)."""
    if force in {"pytest", "unittest"}:
        return force
    return "pytest" if module_python_disponible(python_du_projet(racine), "pytest", racine) else "unittest"


def _arguments_unittest(racine: Path) -> list[str]:
    for dossier in ("tests", "test"):
        if (racine / dossier).is_dir():
            # -t . seulement si le dossier est un paquet ; sinon unittest refuse de le parcourir.
            return ["discover", "-s", dossier, *(["-t", "."] if (racine / dossier / "__init__.py").is_file() else [])]
    return ["discover", "-s", ".", "-p", "test*.py"]


def lancer_tests(
    racine: Path, journal: Journal, delai: float, force_lanceur: Optional[str] = None, force_couverture: Optional[str] = None,
) -> ResultatTests:
    python = python_du_projet(racine)
    lanceur = lanceur_de_tests(racine, force_lanceur)
    with tempfile.TemporaryDirectory(prefix="sendo-py-") as tmp:
        dossier = Path(tmp)
        junit = dossier / "junit.xml"
        if lanceur == "pytest":
            args = ["-q", "-p", "no:cacheprovider", "-o", "junit_family=xunit1", f"--junitxml={junit}"]
        else:
            args = _arguments_unittest(racine)

        avec_coverage = force_couverture != "sendo" and module_python_disponible(python, "coverage", racine)
        if avec_coverage:
            donnees = dossier / ".coverage"
            ex = lancer(f"{lanceur} + coverage.py",
                        [python, "-m", "coverage", "run", f"--data-file={donnees}", f"--source={racine}", "-m", lanceur, *args],
                        racine, journal, delai)
        else:
            sortie_traceur = dossier / "traceur.json"
            ex = lancer(f"{lanceur} + couverture Sendo", [python, str(TRACEUR), str(racine), str(sortie_traceur), lanceur, *args],
                        racine, journal, delai)

        resultat = ResultatTests(lanceur=lanceur)
        if ex.delai_depasse:
            resultat.erreur = f"les tests ont dépassé le délai de {delai:.0f} s"
            return resultat
        if ex.code is None:
            resultat.erreur = f"impossible de lancer {lanceur} : {derniere_ligne(ex.erreurs)}"
            return resultat

        if lanceur == "pytest":
            _lire_junit(racine, junit, resultat, ex.sortie + ex.erreurs)
            if ex.code == 5:  # pytest : aucun test collecté
                resultat.total = 0
        else:
            _lire_unittest(racine, ex.erreurs + ex.sortie, ex.code, resultat)

        if avec_coverage:
            json_cov = dossier / "couverture.json"
            lancer("coverage.py json", [python, "-m", "coverage", "json", f"--data-file={dossier / '.coverage'}", "-o", str(json_cov), "-q"],
                   racine, journal, 120)
            resultat.couverture = _lire_coverage_json(racine, json_cov)
            resultat.source_couverture = "coverage.py"
        else:
            resultat.couverture = _lire_traceur(racine, dossier / "traceur.json")
            resultat.source_couverture = "couverture de secours Sendo, coverage.py absent"
            journal.notes.append("couverture Python mesurée par Sendo ; plus précise avec « pip install coverage »")
    return resultat


def _lire_junit(racine: Path, chemin: Path, resultat: ResultatTests, sortie: str) -> None:
    if not chemin.is_file():
        resultat.erreur = "pytest n'a produit aucun résultat : " + derniere_ligne(sortie)
        return
    try:
        arbre = ET.parse(chemin)
    except ET.ParseError as e:
        resultat.erreur = f"résultat pytest illisible : {e}"
        return
    for cas in arbre.iter("testcase"):
        resultat.total += 1
        defaut = cas.find("failure")
        if defaut is None:
            defaut = cas.find("error")
        if defaut is None:
            continue
        fichier = cas.get("file") or (cas.get("classname", "").replace(".", "/").rsplit("/", 1)[0] + ".py")
        ligne = int(cas.get("line") or 0) + (1 if cas.get("line") else 0)
        message = (defaut.get("message") or defaut.text or "").strip().splitlines()
        resultat.echecs.append(EchecTest(cas.get("name", "?"), relatif(racine, fichier) or fichier, ligne, message[0][:160] if message else ""))
    # Erreurs de collecte (import impossible) : pytest les note comme des tests en erreur, déjà comptées ci-dessus.


def _lire_unittest(racine: Path, sortie: str, code: int, resultat: ResultatTests) -> None:
    m = MOTIF_RAN.search(sortie)
    resultat.total = int(m.group(1)) if m else 0
    blocs = re.split(r"^={50,}$", sortie, flags=re.M)
    for bloc in blocs:
        entete = MOTIF_UNITTEST_ECHEC.search(bloc)
        if not entete:
            continue
        chemin, ligne = "", 0
        for t in MOTIF_TRACE.finditer(bloc):
            rel = relatif(racine, t.group("fichier"))
            if rel:
                chemin, ligne = rel, int(t.group("ligne"))
        # Bloc : en-tête, tirets, trace d'appel, tirets, puis le résumé « Ran N tests » pour le dernier bloc.
        morceaux = re.split(r"^-{50,}$", bloc, flags=re.M)
        trace = morceaux[1] if len(morceaux) > 1 else bloc
        resultat.echecs.append(EchecTest(entete.group("nom"), chemin, ligne, derniere_ligne(trace, 160) if trace.strip() else ""))
    if code != 0 and not resultat.echecs:
        if resultat.total == 0:
            if "NO TESTS RAN" not in sortie:
                resultat.erreur = "unittest n'a pas pu lancer les tests : " + derniere_ligne(sortie)
        else:
            resultat.erreur = "unittest a échoué sans détail : " + derniere_ligne(sortie)


def _lire_coverage_json(racine: Path, chemin: Path) -> Optional[dict[str, tuple[int, int]]]:
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    couverture = {}
    for fichier, info in donnees.get("files", {}).items():
        rel = relatif(racine, fichier)
        if rel:
            r = info.get("summary", {})
            couverture[rel] = (int(r.get("covered_lines", 0)), int(r.get("num_statements", 0)))
    return couverture


def lignes_executables(texte: str) -> set[int]:
    """Lignes qui portent du code, d'après les objets code compilés (comme coverage.py, en plus simple)."""
    try:
        code = compile(texte, "<sendo>", "exec", dont_inherit=True)
    except (SyntaxError, ValueError):
        return set()
    lignes: set[int] = set()
    pile = [code]
    while pile:
        c = pile.pop()
        for _, _, ligne in c.co_lines():
            if ligne:
                lignes.add(ligne)
        pile.extend(k for k in c.co_consts if hasattr(k, "co_lines"))
    # Les docstrings seules ne comptent pas.
    try:
        arbre = ast.parse(texte)
    except SyntaxError:
        return lignes
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and noeud.body:
            premier = noeud.body[0]
            if isinstance(premier, ast.Expr) and isinstance(getattr(premier, "value", None), ast.Constant) and isinstance(premier.value.value, str):
                lignes.difference_update(range(premier.lineno, (premier.end_lineno or premier.lineno) + 1))
    return lignes


def _lire_traceur(racine: Path, chemin: Path) -> Optional[dict[str, tuple[int, int]]]:
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    couverture = {}
    for rel, executees in donnees.get("lignes", {}).items():
        try:
            texte = (racine / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        executables = lignes_executables(texte)
        if executables:
            couverture[rel] = (len(executables & set(executees)), len(executables))
    return couverture


def couverture_fichier_non_charge(texte: str) -> tuple[int, int]:
    """Un fichier jamais importé pendant les tests : 0 ligne couverte."""
    return 0, len(lignes_executables(texte))


# ---------------------------------------------------------------------------
# Linter : ruff, ou linter de secours
# ---------------------------------------------------------------------------


def lancer_ruff(racine: Path, journal: Journal, delai: float, fichiers: Optional[list[str]] = None) -> Optional[list[Probleme]]:
    commande = commande_python(racine, "ruff")
    if commande is None:
        return None
    ex = lancer("ruff", [*commande, "check", "--output-format=json", "--no-cache", "--exit-zero", *(fichiers or ["."])], racine, journal, delai)
    try:
        donnees = json.loads(ex.sortie or "[]")
    except json.JSONDecodeError:
        journal.notes.append("ruff a répondu dans un format inattendu : " + derniere_ligne(ex.erreurs or ex.sortie))
        return []
    problemes = []
    for d in donnees:
        rel = relatif(racine, d.get("filename", ""))
        if rel:
            ligne = int((d.get("location") or {}).get("row") or 1)
            problemes.append(Probleme(rel, ligne, d.get("code") or "syntaxe", d.get("message", ""), "ruff"))
    return problemes


def linter_de_secours(chemin: str, texte: str) -> list[Probleme]:
    """Erreurs sûres, sans outil : syntaxe, import inutilisé (F401), comparaison à None (E711)."""
    try:
        arbre = ast.parse(texte)
    except SyntaxError as e:
        return [Probleme(chemin, e.lineno or 1, "syntaxe", f"erreur de syntaxe : {e.msg}", "linter de secours")]
    problemes = []
    if not chemin.endswith("__init__.py"):
        importes: dict[str, int] = {}
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.Import):
                for alias in noeud.names:
                    importes[(alias.asname or alias.name).split(".")[0]] = noeud.lineno
            elif isinstance(noeud, ast.ImportFrom) and noeud.module != "__future__":
                for alias in noeud.names:
                    if alias.name != "*":
                        importes[alias.asname or alias.name] = noeud.lineno
        utilises = {n.id for n in ast.walk(arbre) if isinstance(n, ast.Name)}
        utilises |= {n.value.id for n in ast.walk(arbre) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
        exportes = set()
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.Assign) and any(isinstance(c, ast.Name) and c.id == "__all__" for c in noeud.targets):
                if isinstance(noeud.value, (ast.List, ast.Tuple)):
                    exportes |= {e.value for e in noeud.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
        lignes = texte.splitlines()
        for nom, ligne in sorted(importes.items(), key=lambda x: x[1]):
            if nom not in utilises and nom not in exportes and "noqa" not in lignes[ligne - 1]:
                problemes.append(Probleme(chemin, ligne, "F401", f"« {nom} » importé mais jamais utilisé", "linter de secours"))
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Compare):
            for op, droite in zip(noeud.ops, noeud.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(droite, ast.Constant) and droite.value is None:
                    attendu = "is None" if isinstance(op, ast.Eq) else "is not None"
                    problemes.append(Probleme(chemin, noeud.lineno, "E711", f"comparaison à None : écrire « {attendu} »", "linter de secours"))
    return problemes


# ---------------------------------------------------------------------------
# Typage : mypy (seulement si le projet le configure)
# ---------------------------------------------------------------------------


def mypy_configure(racine: Path) -> bool:
    if (racine / "mypy.ini").is_file() or (racine / ".mypy.ini").is_file():
        return True
    pyproject = racine / "pyproject.toml"
    if pyproject.is_file():
        try:
            if "mypy" in tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}):
                return True
        except (tomllib.TOMLDecodeError, OSError):
            pass
    setup = racine / "setup.cfg"
    if setup.is_file():
        lecteur = configparser.ConfigParser()
        try:
            lecteur.read(setup, encoding="utf-8")
            return lecteur.has_section("mypy")
        except configparser.Error:
            return False
    return False


def lancer_mypy(racine: Path, journal: Journal, delai: float, fichiers: Optional[list[str]] = None) -> Optional[list[Probleme]]:
    """mypy avec la configuration du projet ; son cache va dans un dossier temporaire."""
    commande = commande_python(racine, "mypy")
    if commande is None:
        return None
    with tempfile.TemporaryDirectory(prefix="sendo-mypy-") as cache:
        ex = lancer("mypy", [*commande, f"--cache-dir={cache}", "--show-column-numbers", "--no-error-summary",
                             "--no-pretty", "--no-color-output", *(fichiers or ([] if _mypy_liste_ses_fichiers(racine) else ["."]))],
                   racine, journal, delai)
    return list(_problemes_mypy(racine, ex.sortie))


def _mypy_liste_ses_fichiers(racine: Path) -> bool:
    """La configuration mypy du projet dit déjà quels fichiers vérifier (« files = ... »)."""
    for nom in ("mypy.ini", ".mypy.ini", "setup.cfg", "pyproject.toml"):
        chemin = racine / nom
        if chemin.is_file() and re.search(r"^\s*files\s*=", chemin.read_text(encoding="utf-8", errors="replace"), re.M):
            return True
    return False


def _problemes_mypy(racine: Path, sortie: str) -> Iterable[Probleme]:
    for m in MOTIF_MYPY.finditer(sortie):
        rel = relatif(racine, m.group("fichier"))
        if rel:
            yield Probleme(rel, int(m.group("ligne")), m.group("code") or "mypy", m.group("message").strip(), "mypy")
