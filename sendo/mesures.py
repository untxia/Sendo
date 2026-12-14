"""Mesures d'un projet : détecte sa pile, lance chaque outil une seule fois et range les résultats.

Les vérifications S01 à S05 lisent ces mesures au lieu de relancer les outils.
"""

from __future__ import annotations

import ast
import contextvars
import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ikerle.modeles import Projet

from .adaptateurs import js, python
from .adaptateurs.base import DELAI_PAR_DEFAUT, Journal, Probleme, ResultatTests

SEUILS_PAR_DEFAUT = {
    "couverture": 60,  # % de lignes couvertes sur les parties critiques (S03)
    "any_max": 10,  # nombre de « any » toléré en TypeScript (S04)
    "annotations_min": 80,  # % de fonctions publiques Python annotées (S04)
    "fonction_max_lignes": 50,  # M01
    "fichier_max_lignes": 400,  # M02
    "complexite_max": 10,  # M03 : au-dessus, gravité moyenne
    "complexite_elevee": 20,  # M03 : au-dessus, gravité élevée
    "duplication_max": 5,  # M04 : % de lignes dupliquées
    "fichier_lourd_ko": 500,  # C08 : fichier servi au navigateur
    "charge_p95_ms": 500,  # C09 : temps de réponse du 95e centile sous charge
    "charge_erreurs_pct": 1,  # C09 : % de requêtes en erreur sous charge
    "dette_baisse": 5,  # sendo dette : points perdus d'un mois à l'autre avant une alerte
}
@dataclass(frozen=True)
class TypeProjet:
    """Ce qui change d'un type de projet à l'autre (clé « type » de .sendo.json, posée par sendo init)."""

    nom: str
    regle: str
    echec_sur: str  # gravité à partir de laquelle « sendo verifie » rend le code 1
    charge: bool  # test de charge attendu avant une mise en ligne (C09 « non mesurée » sinon)
    evals: bool  # questions de référence obligatoires si le projet appelle un modèle (S12)


TYPES_PROJET = {
    "vitrine": TypeProjet("site vitrine", "tests des formulaires et des pages clés, pas de test de charge poussé", "elevee", False, False),
    "saas": TypeProjet("appli ou SaaS", "seuils complets, test de charge avant chaque mise en ligne", "elevee", True, False),
    "agent": TypeProjet("agent IA", "questions de référence obligatoires, coût par requête suivi", "elevee", True, True),
    "prototype": TypeProjet("prototype", "seuls les problèmes critiques bloquent", "critique", False, False),
}

EXTENSIONS_JS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts", ".svelte", ".vue")
EXTENSIONS_JS_PUR = (".js", ".mjs", ".cjs")
MOTIF_TEST_JS = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$")
DOSSIERS_TESTS = {"tests", "test", "__tests__", "spec"}
MANIFESTES = ("package.json", "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "README.md")
MOTIF_ANY = re.compile(r"(?::\s*any\b|\bas\s+any\b|<any>|\bany\[\])")


@dataclass
class Options:
    """Réglages d'une vérification, posés par ``verifier`` et lus par les règles."""

    reglages: dict = field(default_factory=dict)  # contenu de .sendo.json
    changed: bool = False
    force_lanceur_python: Optional[str] = None  # « pytest » ou « unittest » (tests de Sendo)
    force_couverture: Optional[str] = None  # « sendo » pour imposer la couverture de secours
    mesures: Optional["Mesures"] = None  # rempli par ``mesurer`` pour le rapport
    couts: list = field(default_factory=list)  # coût par requête de chaque appel au modèle (C10)
    avertissements: list = field(default_factory=list)  # lignes « ! » ajoutées par les règles (C09 non mesurée)

    @property
    def seuils(self) -> dict:
        seuils = dict(SEUILS_PAR_DEFAUT)
        donnees = self.reglages.get("seuils")
        if isinstance(donnees, dict):
            seuils.update({k: v for k, v in donnees.items() if isinstance(v, (int, float))})
        return seuils

    @property
    def type_projet(self) -> Optional[TypeProjet]:
        """Type déclaré dans .sendo.json ; sans type, Sendo garde son comportement par défaut (proche de « saas »)."""
        return TYPES_PROJET.get(str(self.reglages.get("type", "")).lower())

    @property
    def delai(self) -> float:
        try:
            return float(self.reglages.get("delai_outil", DELAI_PAR_DEFAUT))
        except (TypeError, ValueError):
            return DELAI_PAR_DEFAUT

    @property
    def parties_critiques(self) -> list[str]:
        valeur = self.reglages.get("parties_critiques")
        return [str(v) for v in valeur] if isinstance(valeur, list) else []


OPTIONS: contextvars.ContextVar[Options] = contextvars.ContextVar("sendo_options", default=Options())


def est_test(chemin: str) -> bool:
    morceaux = chemin.split("/")
    nom = morceaux[-1]
    if any(m in DOSSIERS_TESTS for m in morceaux[:-1]):
        return True
    if nom.endswith(".py"):
        return nom.startswith("test_") or nom.endswith("_test.py") or nom == "conftest.py"
    return bool(MOTIF_TEST_JS.search(nom))


def est_source(chemin: str) -> bool:
    """Fichier de code de l'application (hors tests, configuration et déclarations de types)."""
    nom = chemin.rsplit("/", 1)[-1]
    if est_test(chemin) or nom.endswith(".d.ts") or re.search(r"\.config\.[cm]?[jt]s$", nom) or nom in {"setup.py", "conftest.py"}:
        return False
    return nom.endswith(".py") or nom.endswith(EXTENSIONS_JS)


@dataclass
class Mesures:
    racine: Path
    journal: Journal = field(default_factory=Journal)
    sources: list[str] = field(default_factory=list)
    tests: list[str] = field(default_factory=list)
    dossiers_tests_vides: list[str] = field(default_factory=list)
    python: bool = False
    js: bool = False
    tsconfig: bool = False
    package: dict = field(default_factory=dict)
    suites: list[ResultatTests] = field(default_factory=list)
    lint: dict[str, list[Probleme]] = field(default_factory=dict)  # outil -> problèmes
    types: dict[str, list[Probleme]] = field(default_factory=dict)
    couverture: dict[str, tuple[int, int]] = field(default_factory=dict)  # parties critiques seulement
    couverture_mesuree: bool = False
    tests_lances: bool = False

    @property
    def manifeste(self) -> str:
        for nom in MANIFESTES:
            if (self.racine / nom).is_file():
                return nom
        return (self.sources or self.tests or ["."])[0]


def _dossiers_tests_vides(racine: Path, chemins: list[str]) -> list[str]:
    vides = []
    for nom in sorted(DOSSIERS_TESTS):
        dossier = racine / nom
        if dossier.is_dir() and not any(c.startswith(nom + "/") and est_test(c) and c.endswith((".py", *EXTENSIONS_JS)) for c in chemins):
            vides.append(nom)
    return vides


def _utilise_node_test(projet: Projet, tests: list[str]) -> bool:
    for chemin in tests:
        f = projet.fichier(chemin)
        if f and re.search(r"""from\s+['"]node:test['"]|require\(\s*['"]node:test['"]\s*\)""", f.texte):
            return True
    return False


def mesurer(projet: Projet, options: Optional[Options] = None) -> Mesures:
    """Lance une fois les outils utiles au projet (mis en cache sur le projet)."""
    deja = projet.__dict__.get("_sendo_mesures")
    if deja is not None:
        return deja
    options = options or OPTIONS.get()
    racine = projet.racine
    m = Mesures(racine=racine)
    projet.__dict__["_sendo_mesures"] = m
    options.mesures = m
    chemins = projet.tous_les_chemins
    code = [c for c in chemins if c.endswith((".py", *EXTENSIONS_JS))]
    m.sources = [c for c in code if est_source(c)]
    m.tests = [c for c in code if est_test(c)]
    m.dossiers_tests_vides = _dossiers_tests_vides(racine, chemins)
    m.python = any(c.endswith(".py") for c in code)
    m.package = js.lire_package(racine) if (racine / "package.json").is_file() else {}
    m.js = bool(m.package) or any(c.endswith(EXTENSIONS_JS) for c in code)
    m.tsconfig = (racine / "tsconfig.json").is_file()
    seulement: Optional[set[str]] = getattr(projet, "seulement", None) if options.changed else None

    # Tests et couverture (S02, S03) : pas au commit (--changed), seulement au push et avant une mise en ligne.
    if options.changed:
        m.journal.notes.append("--changed : linter et types sur les fichiers modifiés ; tests et couverture non relancés")
    else:
        _mesurer_tests(projet, m, options)
    py_cibles = [c for c in chemins if c.endswith(".py") and (seulement is None or c in seulement)]
    js_cibles = [c for c in chemins if c.endswith(EXTENSIONS_JS) and (seulement is None or c in seulement)]
    _mesurer_lint(projet, m, options, py_cibles, js_cibles, seulement is not None)
    _mesurer_types(m, options, py_cibles, seulement is not None)
    if seulement is not None:
        for groupe in (m.lint, m.types):
            for outil in groupe:
                groupe[outil] = [p for p in groupe[outil] if p.chemin in seulement]
    return m


def _mesurer_tests(projet: Projet, m: Mesures, options: Options) -> None:
    """Tests et couverture (S02, S03) : pytest ou unittest, Vitest, Jest ou node --test."""
    tests_py = [t for t in m.tests if t.endswith(".py")]
    tests_js = [t for t in m.tests if t.endswith(EXTENSIONS_JS)]
    if tests_py:
        m.suites.append(python.lancer_tests(m.racine, m.journal, options.delai, options.force_lanceur_python, options.force_couverture))
    if m.js and (tests_js or js.script_test(m.package)):
        _suite_js(projet, m, options, tests_js)
    m.tests_lances = bool(m.suites)
    _couverture(projet, m, options)


def _suite_js(projet: Projet, m: Mesures, options: Options, tests_js: list[str]) -> None:
    lanceur = js.lanceur_js(m.racine, m.package, _utilise_node_test(projet, tests_js))
    if lanceur is None:
        if tests_js:
            m.journal.absent("S02", "tests JavaScript", "aucun lanceur de tests reconnu (Vitest, Jest ou node --test)", "npm i -D vitest")
        return
    if lanceur in ("node --test", "tsx --test") and js.node_disponible() is None:
        m.journal.absent("S02", "Node.js", "Node.js est introuvable sur ce poste", "installer Node.js 22 ou plus")
        return
    suite = js.lancer_tests(m.racine, m.package, lanceur, m.journal, options.delai)
    if "pas installé" in suite.erreur:
        m.journal.absent("S02", lanceur, suite.erreur)
    else:
        m.suites.append(suite)


def _mesurer_lint(projet: Projet, m: Mesures, options: Options, py_cibles: list[str], js_cibles: list[str], partiel: bool) -> None:
    """Linter (S05) : ruff ou le linter de secours, ESLint ou node --check."""
    racine, delai = m.racine, options.delai
    if py_cibles:
        resultat = python.lancer_ruff(racine, m.journal, delai, py_cibles if partiel else None)
        if resultat is None:
            m.journal.notes.append("ruff absent : linter de secours de Sendo (pip install ruff pour une analyse complète)")
            resultat = []
            for c in py_cibles:
                f = projet.fichier(c)
                if f is not None:
                    resultat.extend(python.linter_de_secours(c, f.texte))
            m.lint["linter de secours"] = resultat
        else:
            m.lint["ruff"] = resultat
    if js_cibles:
        if js.eslint_configure(racine, m.package):
            resultat = js.lancer_eslint(racine, m.journal, delai, js_cibles if partiel else None)
            if resultat is None:
                m.journal.absent("S05", "ESLint", "ESLint est configuré mais pas installé", "npm install")
            else:
                m.lint["ESLint"] = resultat
        else:
            purs = [c for c in js_cibles if c.endswith(EXTENSIONS_JS_PUR)]
            resultat = js.verifier_syntaxe(racine, purs, m.journal, delai)
            if resultat is not None:
                m.lint["node --check"] = resultat
            m.journal.absent("S05", "ESLint", "aucun ESLint configuré, seule la syntaxe JavaScript est vérifiée",
                             "npm i -D eslint @eslint/js, puis un eslint.config.js", partielle=True)


def _mesurer_types(m: Mesures, options: Options, py_cibles: list[str], partiel: bool) -> None:
    """Typage (S04) : tsc et mypy seulement si le projet les configure."""
    racine, delai = m.racine, options.delai
    if m.tsconfig:
        resultat = js.lancer_tsc(racine, m.journal, delai)
        if resultat is None:
            m.journal.absent("S04", "tsc", "tsconfig.json présent mais TypeScript n'est pas installé dans le projet", "npm i -D typescript")
        else:
            m.types["tsc"] = resultat
    elif any(c.endswith(EXTENSIONS_JS_PUR) for c in m.sources) and not _check_js(racine):
        m.journal.absent("S04", "typage JavaScript", "JavaScript sans TypeScript ni checkJs, les types ne sont pas vérifiés",
                         "un jsconfig.json avec « checkJs »: true, ou // @ts-check en tête des fichiers")
    if m.python and python.mypy_configure(racine):
        resultat = python.lancer_mypy(racine, m.journal, delai, py_cibles if partiel else None)
        if resultat is None:
            m.journal.absent("S04", "mypy", "mypy est configuré mais pas installé", "pip install mypy")
        else:
            m.types["mypy"] = resultat


def _couverture(projet: Projet, m: Mesures, options: Options) -> None:
    """Couverture des parties critiques : fichiers jamais chargés par les tests comptés à 0 %."""
    if not m.suites:
        return
    mesuree: dict[str, tuple[int, int]] = {}
    piles = set()
    for suite in m.suites:
        # Une suite qui n'a pas tourné ne mesure rien : S02 le signale déjà, S03 ne compte pas 0 %.
        if suite.couverture is not None and not suite.erreur:
            mesuree.update(suite.couverture)
            piles.add("python" if suite.lanceur in {"pytest", "unittest"} else "js")
    if not piles:
        if any(s.total for s in m.suites):
            m.journal.absent("S03", "couverture", "aucun outil de couverture n'a répondu", "pip install coverage, ou Node 22 et plus")
        return
    motifs = options.parties_critiques
    for chemin in m.sources:
        pile = "python" if chemin.endswith(".py") else "js"
        if pile not in piles:
            continue
        if motifs and not any(fnmatch.fnmatch(chemin, motif) for motif in motifs):
            continue
        if chemin in mesuree:
            couvertes, total = mesuree[chemin]
        else:
            f = projet.fichier(chemin)
            if f is None:
                continue
            if pile == "python":
                couvertes, total = python.couverture_fichier_non_charge(f.texte)
            else:
                couvertes, total = 0, js.lignes_de_code_js(f.texte)
        if total > 0:
            m.couverture[chemin] = (couvertes, total)
    m.couverture_mesuree = bool(m.couverture)


def _check_js(racine: Path) -> bool:
    """jsconfig.json avec checkJs : les types JavaScript sont vérifiés par l'éditeur et tsc."""
    chemin = racine / "jsconfig.json"
    if not chemin.is_file():
        return False
    donnees = lire_tsconfig(chemin.read_text(encoding="utf-8", errors="replace")) or {}
    options = donnees.get("compilerOptions")
    return isinstance(options, dict) and options.get("checkJs") is True


def fonctions_publiques_python(texte: str) -> list[tuple[str, int, bool]]:
    """(nom, ligne, annotée) des fonctions publiques d'un module : fonctions et méthodes sans « _ » initial."""
    try:
        arbre = ast.parse(texte)
    except (SyntaxError, ValueError):
        return []
    resultat = []

    def visiter(corps: list[ast.stmt], dans_classe: bool) -> None:
        for noeud in corps:
            if isinstance(noeud, ast.ClassDef) and not noeud.name.startswith("_"):
                visiter(noeud.body, True)
            elif isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef)) and not noeud.name.startswith("_"):
                args = noeud.args
                tous = args.posonlyargs + args.args + args.kwonlyargs
                if dans_classe and tous and tous[0].arg in {"self", "cls"}:
                    tous = tous[1:]
                if args.vararg:
                    tous.append(args.vararg)
                if args.kwarg:
                    tous.append(args.kwarg)
                annotee = noeud.returns is not None and all(a.annotation is not None for a in tous)
                resultat.append((noeud.name, noeud.lineno, annotee))

    visiter(arbre.body, False)
    return resultat


def lire_tsconfig(texte: str) -> Optional[dict]:
    """tsconfig.json accepte commentaires et virgules finales (JSONC)."""
    import json

    sans_commentaires = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", texte, flags=re.S)
    sans_virgules = re.sub(r",(\s*[}\]])", r"\1", sans_commentaires)
    try:
        donnees = json.loads(sans_virgules)
    except json.JSONDecodeError:
        return None
    return donnees if isinstance(donnees, dict) else None


def compter_any(texte: str) -> list[int]:
    """Lignes des « any » explicites d'un fichier TypeScript (hors commentaires de ligne)."""
    lignes = []
    for i, ligne in enumerate(texte.splitlines(), 1):
        code = ligne.split("//", 1)[0]
        lignes.extend([i] * len(MOTIF_ANY.findall(code)))
    return lignes
