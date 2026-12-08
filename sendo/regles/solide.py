"""S. Solide : ça ne se casse pas. S01 à S05 sont actives en phase 1."""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from ikerle.modeles import Confiance, Constat, Gravite, Projet, Regle

from ..adaptateurs.base import Probleme
from ..mesures import OPTIONS, compter_any, fonctions_publiques_python, lire_tsconfig, mesurer

EXEMPLE_TEST_PY = '''import unittest

from calcul import doubler


class TestCalcul(unittest.TestCase):
    def test_doubler(self) -> None:
        self.assertEqual(doubler(2), 4)
'''
EXEMPLE_CODE_PY = '''def doubler(x: int) -> int:
    """Renvoie le double de x."""
    return x * 2
'''


def _exemples(remplacer: dict[str, str] | None = None) -> dict[str, str]:
    """Petit projet sain (code annoté et testé) ; ``remplacer`` change ou ajoute des fichiers."""
    return {"calcul.py": EXEMPLE_CODE_PY, "tests/test_calcul.py": EXEMPLE_TEST_PY, **(remplacer or {})}


def _fichiers(n: int) -> str:
    return f"{n} fichier{'s' if n > 1 else ''}"


def _sure(regle: Regle, chemin: str, ligne: int, message: str) -> Constat:
    return regle.constat(chemin, ligne, message, confiance=Confiance.SURE)


def _exemples_problemes(problemes: list[Probleme], nb: int = 3) -> str:
    return " ; ".join(f"{p.code} {p.chemin}:{p.ligne} {p.message}" for p in problemes[:nb])


def _resume_problemes(regle: Regle, outil: str, problemes: list[Probleme], nature: str) -> Iterable[Constat]:
    if not problemes:
        return
    problemes = sorted(problemes, key=lambda p: (p.chemin, p.ligne))
    fichiers = len({p.chemin for p in problemes})
    codes = Counter(p.code for p in problemes).most_common(3)
    detail = ", ".join(f"{code} ×{n}" for code, n in codes)
    premier = problemes[0]
    yield _sure(
        regle, premier.chemin, premier.ligne,
        f"{len(problemes)} {nature}{'s' if len(problemes) > 1 else ''} {outil} dans {fichiers} fichier{'s' if fichiers > 1 else ''} "
        f"({detail}) : {_exemples_problemes(problemes)}",
    )


# ---------------------------------------------------------------------------
# S01 · Aucun test, ou dossier de tests vide
# ---------------------------------------------------------------------------


def detecter_s01(projet: Projet) -> Iterable[Constat]:
    m = mesurer(projet)
    if not m.sources or m.tests:
        return
    if m.dossiers_tests_vides:
        vides = ", ".join(d + "/" for d in m.dossiers_tests_vides)
        message = f"dossier {vides} vide : aucun test pour {_fichiers(len(m.sources))} de code"
    else:
        message = f"aucun test pour {_fichiers(len(m.sources))} de code"
    yield _sure(S01, m.manifeste, 1, message)


S01 = Regle(
    id="S01", titre="Aucun test, ou dossier de tests vide", gravite=Gravite.ELEVEE, owasp=(), methode="O",
    motif="aucun fichier test_*.py, *_test.py, *.test.*, *.spec.* ni dossier tests/ rempli",
    conditions="le projet contient du code Python, JavaScript ou TypeScript",
    correctif="demander à Proba les premiers tests des parties critiques",
    exemple_vulnerable={"calcul.py": EXEMPLE_CODE_PY, "tests/LISEZMOI.md": "Les tests viendront plus tard.\n"},
    exemple_sain=_exemples(),
    detecter=detecter_s01, portee="projet",
)


# ---------------------------------------------------------------------------
# S02 · Tests qui échouent
# ---------------------------------------------------------------------------


def detecter_s02(projet: Projet) -> Iterable[Constat]:
    m = mesurer(projet)
    for suite in m.suites:
        if suite.erreur:
            yield _sure(S02, m.manifeste, 1, f"la suite {suite.lanceur} ne tourne pas : {suite.erreur}")
            continue
        if not suite.echecs:
            continue
        premier = next((e for e in suite.echecs if e.chemin), suite.echecs[0])
        details = " ; ".join(
            f"{e.nom} ({e.chemin}:{e.ligne})" + (f" {e.message}" if e.message else "") if e.chemin else e.nom
            for e in suite.echecs[:3]
        )
        total = f" sur {suite.total}" if suite.total else ""
        yield _sure(
            S02, premier.chemin or m.manifeste, premier.ligne or 1,
            f"{suite.nb_echecs} test{'s' if suite.nb_echecs > 1 else ''}{total} en échec ({suite.lanceur}) : {details}",
        )


S02 = Regle(
    id="S02", titre="Tests qui échouent", gravite=Gravite.CRITIQUE, owasp=(), methode="O",
    motif="la suite de tests du projet (pytest, unittest, Vitest, Jest, node --test) signale un échec ou ne tourne pas",
    conditions="des tests existent ; pas avec --changed",
    correctif="réparer le code ou le test avant toute fusion",
    exemple_vulnerable=_exemples({"tests/test_calcul.py": EXEMPLE_TEST_PY.replace("doubler(2), 4", "doubler(2), 5")}),
    exemple_sain=_exemples(),
    detecter=detecter_s02, portee="projet",
)


# ---------------------------------------------------------------------------
# S03 · Couverture des parties critiques sous le seuil
# ---------------------------------------------------------------------------


def detecter_s03(projet: Projet) -> Iterable[Constat]:
    m = mesurer(projet)
    if not m.couverture_mesuree:
        return
    seuil = float(OPTIONS.get().seuils["couverture"])
    couvertes = sum(c for c, _ in m.couverture.values())
    total = sum(t for _, t in m.couverture.values())
    if total == 0:
        return
    taux = 100 * couvertes / total
    if taux >= seuil:
        return
    faibles = sorted(m.couverture.items(), key=lambda x: (x[1][0] / x[1][1], -x[1][1]))
    detail = ", ".join(f"{chemin} {100 * c / t:.0f} %" for chemin, (c, t) in faibles[:3])
    yield _sure(
        S03, faibles[0][0], 1,
        f"couverture des parties critiques {taux:.0f} % (seuil {seuil:.0f} %, {couvertes}/{total} lignes) ; les moins couvertes : {detail}",
    )


CODE_PEU_COUVERT = EXEMPLE_CODE_PY + '''

def tripler(x: int) -> int:
    """Renvoie le triple de x."""
    resultat = x * 3
    return resultat


def moyenne(valeurs: list[float]) -> float:
    """Moyenne d'une liste non vide."""
    if not valeurs:
        raise ValueError("liste vide")
    total = sum(valeurs)
    return total / len(valeurs)


def borner(x: int, bas: int, haut: int) -> int:
    """Ramène x entre bas et haut."""
    if x < bas:
        return bas
    if x > haut:
        return haut
    return x
'''

S03 = Regle(
    id="S03", titre="Couverture des parties critiques sous 60 %", gravite=Gravite.ELEVEE, owasp=(), methode="O",
    motif="lignes couvertes par les tests / lignes de code des parties critiques (par défaut tout le code hors tests)",
    conditions="des tests tournent ; seuil et parties critiques réglables dans .sendo.json",
    correctif="demander à Proba des tests pour les fichiers les moins couverts",
    exemple_vulnerable=_exemples({"calcul.py": CODE_PEU_COUVERT}),
    exemple_sain=_exemples(),
    detecter=detecter_s03, portee="projet",
)


# ---------------------------------------------------------------------------
# S04 · Typage faible
# ---------------------------------------------------------------------------


def _tsconfig_strict(projet: Projet, chemin: str = "tsconfig.json", profondeur: int = 0) -> tuple[bool | None, int]:
    """(strict ?, ligne de compilerOptions). None si on ne peut pas savoir (extends d'un paquet)."""
    f = projet.fichier(chemin)
    if f is None:
        return None, 1
    donnees = lire_tsconfig(f.texte)
    if donnees is None:
        return None, 1
    ligne = next((i for i, texte in enumerate(f.lignes, 1) if "compilerOptions" in texte), 1)
    options = donnees.get("compilerOptions") if isinstance(donnees.get("compilerOptions"), dict) else {}
    if "strict" in options:
        return options.get("strict") is True, ligne
    parent = donnees.get("extends")
    if isinstance(parent, str) and parent.startswith(".") and profondeur < 5:
        base = (projet.racine / chemin).parent / parent
        if not base.suffix:
            base = base.with_suffix(".json")
        try:
            rel = base.resolve().relative_to(projet.racine.resolve()).as_posix()
        except ValueError:
            return None, ligne
        strict, _ = _tsconfig_strict(projet, rel, profondeur + 1)
        return strict, ligne
    if parent:
        return None, ligne
    return False, ligne


def detecter_s04(projet: Projet) -> Iterable[Constat]:
    m = mesurer(projet)
    seuils = OPTIONS.get().seuils
    seulement = getattr(projet, "seulement", None) if OPTIONS.get().changed else None

    if m.tsconfig and (seulement is None or "tsconfig.json" in seulement):
        strict, ligne = _tsconfig_strict(projet)
        if strict is False:
            yield _sure(S04, "tsconfig.json", ligne, "TypeScript sans mode strict (« strict »: true absent de compilerOptions)")

    occurrences: list[tuple[str, int]] = []
    for f in projet.fichiers:
        if f.chemin.endswith((".ts", ".tsx", ".mts", ".cts")) and not f.chemin.endswith(".d.ts") and (seulement is None or f.chemin in seulement):
            occurrences.extend((f.chemin, n) for n in compter_any(f.texte))
    if len(occurrences) > seuils["any_max"]:
        fichiers = len({c for c, _ in occurrences})
        exemples = ", ".join(f"{c}:{n}" for c, n in occurrences[:3])
        yield _sure(S04, occurrences[0][0], occurrences[0][1],
                    f"{len(occurrences)} « any » dans {fichiers} fichier{'s' if fichiers > 1 else ''} (seuil {seuils['any_max']}) : {exemples}")

    publiques: list[tuple[str, str, int, bool]] = []
    for chemin in m.sources:
        if chemin.endswith(".py") and (seulement is None or chemin in seulement):
            f = projet.fichier(chemin)
            if f is not None:
                publiques.extend((chemin, nom, ligne, ok) for nom, ligne, ok in fonctions_publiques_python(f.texte))
    sans = [p for p in publiques if not p[3]]
    if publiques and sans and 100 * (len(publiques) - len(sans)) / len(publiques) < seuils["annotations_min"]:
        exemples = ", ".join(f"{nom} ({chemin}:{ligne})" for chemin, nom, ligne, _ in sans[:3])
        yield _sure(S04, sans[0][0], sans[0][2],
                    f"{len(sans)} fonction{'s' if len(sans) > 1 else ''} publique{'s' if len(sans) > 1 else ''} sur {len(publiques)} "
                    f"sans annotations complètes (seuil {seuils['annotations_min']} % annotées) : {exemples}")

    for outil, problemes in m.types.items():
        yield from _resume_problemes(S04, outil, problemes, "erreur de typage")


CODE_NON_ANNOTE = '''def doubler(x):
    return x * 2


def tripler(x):
    return x * 3


def ajouter(a, b):
    return a + b
'''
TEST_NON_ANNOTE = '''import unittest

from calcul import ajouter, doubler, tripler


class TestCalcul(unittest.TestCase):
    def test_tout(self) -> None:
        self.assertEqual(doubler(2), 4)
        self.assertEqual(tripler(2), 6)
        self.assertEqual(ajouter(2, 3), 5)
'''

S04 = Regle(
    id="S04", titre="Typage faible", gravite=Gravite.MOYENNE, owasp=(), methode="O",
    motif="tsconfig sans strict, « any » nombreux, fonctions publiques Python sans annotations, erreurs tsc ou mypy",
    conditions="TypeScript ou Python ; tsc et mypy seulement s'ils sont configurés et installés dans le projet",
    correctif="activer strict, typer les fonctions publiques, corriger les erreurs de typage",
    exemple_vulnerable={
        "calcul.py": CODE_NON_ANNOTE,
        "tests/test_calcul.py": TEST_NON_ANNOTE,
        "tsconfig.json": '{\n  // configuration TypeScript\n  "compilerOptions": {\n    "target": "ES2022",\n  },\n}\n',
    },
    exemple_sain=_exemples({"tsconfig.json": '{\n  "compilerOptions": {\n    "target": "ES2022",\n    "strict": true\n  }\n}\n'}),
    detecter=detecter_s04, portee="projet",
)


# ---------------------------------------------------------------------------
# S05 · Erreurs signalées par le linter
# ---------------------------------------------------------------------------


def detecter_s05(projet: Projet) -> Iterable[Constat]:
    m = mesurer(projet)
    for outil, problemes in m.lint.items():
        yield from _resume_problemes(S05, outil, problemes, "erreur")


S05 = Regle(
    id="S05", titre="Erreurs signalées par le linter", gravite=Gravite.MOYENNE, owasp=(), methode="O",
    motif="erreurs de ruff ou d'ESLint ; sans eux, linter de secours (syntaxe, import inutilisé, comparaison à None) et node --check",
    conditions="code Python ou JavaScript ; avec --changed, seulement les fichiers modifiés",
    correctif="corriger les erreurs signalées (ruff check --fix ou eslint --fix, après relecture)",
    exemple_vulnerable=_exemples({"calcul.py": 'import os\n\n\ndef doubler(x: int) -> int:\n    """Renvoie le double de x."""\n'
                                 '    if x == None:\n        return 0\n    return x * 2\n'}),
    exemple_sain=_exemples(),
    detecter=detecter_s05, portee="projet",
)


ACTIVES = [S01, S02, S03, S04, S05]
