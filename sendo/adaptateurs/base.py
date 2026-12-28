"""Outils communs aux adaptateurs : trouver un outil, le lancer, ranger ses résultats.

Règles de conduite appliquées ici :
- Sendo n'installe rien : un outil absent donne une commande d'installation, jamais une installation.
- Sendo ne modifie pas le projet vérifié : caches et rapports des outils vont dans un dossier temporaire,
  Python n'écrit pas de ``__pycache__`` (PYTHONDONTWRITEBYTECODE).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

WINDOWS = os.name == "nt"
DELAI_PAR_DEFAUT = 300.0


@dataclass
class Probleme:
    """Une erreur remontée par un outil (linter, typage, test)."""

    chemin: str  # relatif à la racine du projet, séparateur « / »
    ligne: int
    code: str  # ex. F401, TS2322, no-unused-vars
    message: str
    outil: str


@dataclass
class Execution:
    """Trace d'un outil lancé, pour le rapport et le journal."""

    outil: str
    commande: list[str]
    code: Optional[int]
    duree: float
    sortie: str = ""
    erreurs: str = ""
    delai_depasse: bool = False

    @property
    def resume(self) -> str:
        if self.delai_depasse:
            return f"{self.outil} (délai dépassé)"
        return f"{self.outil} ({self.duree:.1f} s)"


@dataclass
class Absent:
    """Un outil utile mais absent : Sendo indique la commande, sans l'installer."""

    verification: str  # ex. S03
    outil: str
    raison: str
    installation: str = ""
    partielle: bool = False  # mesurée en partie seulement (ex. syntaxe JavaScript sans ESLint)

    def texte(self) -> str:
        if self.partielle:
            suite = f" ; pour la mesure complète : {self.installation}" if self.installation else ""
            return f"{self.verification} partielle : {self.raison}{suite}"
        suite = f" ; pour la mesurer : {self.installation}" if self.installation else ""
        return f"{self.verification} non mesurée : {self.raison}{suite}"


@dataclass
class Journal:
    """Ce que les adaptateurs ont lancé ou n'ont pas pu lancer pendant une vérification."""

    executions: list[Execution] = field(default_factory=list)
    absents: list[Absent] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def absent(self, verification: str, outil: str, raison: str, installation: str = "", partielle: bool = False) -> None:
        if not any(a.verification == verification and a.outil == outil for a in self.absents):
            self.absents.append(Absent(verification, outil, raison, installation, partielle))


def environnement() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("NO_COLOR", "1")
    env["FORCE_COLOR"] = "0"
    env["CI"] = env.get("CI", "1")
    return env


def lancer(outil: str, commande: list[str], racine: Path, journal: Journal, delai: float = DELAI_PAR_DEFAUT) -> Execution:
    """Lance une commande dans le projet, sans shell, avec un délai maximal."""
    debut = time.perf_counter()
    try:
        r = subprocess.run(
            commande,
            cwd=racine,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=delai,
            env=environnement(),
            stdin=subprocess.DEVNULL,
        )
        ex = Execution(outil, commande, r.returncode, time.perf_counter() - debut, r.stdout, r.stderr)
    except subprocess.TimeoutExpired as e:
        sortie = e.stdout if isinstance(e.stdout, str) else (e.stdout or b"").decode("utf-8", "replace")
        ex = Execution(outil, commande, None, time.perf_counter() - debut, sortie, "", delai_depasse=True)
    except OSError as e:
        ex = Execution(outil, commande, None, time.perf_counter() - debut, "", str(e))
    journal.executions.append(ex)
    return ex


def derniere_ligne(texte: str, longueur: int = 200) -> str:
    """Dernière ligne utile d'une sortie d'outil (le message d'erreur final), sur une seule ligne."""
    lignes = [s.strip() for s in texte.splitlines() if s.strip() and not set(s.strip()) <= set("~^-=")]
    return (lignes[-1] if lignes else "sans message")[:longueur]


def binaire_node(racine: Path, nom: str) -> Optional[str]:
    """Outil JavaScript installé dans le projet (``node_modules/.bin``). Jamais via npx : npx peut télécharger."""
    dossier = racine / "node_modules" / ".bin"
    for candidat in ([f"{nom}.cmd", f"{nom}.exe", nom] if WINDOWS else [nom]):
        chemin = dossier / candidat
        if chemin.is_file():
            return str(chemin)
    return None


def python_du_projet(racine: Path) -> str:
    """L'interpréteur de l'environnement virtuel du projet s'il existe, sinon celui qui lance Sendo.

    Depuis un sous-dossier (« apps/api »), l'environnement est aussi cherché plus haut, jusqu'à la racine du dépôt.
    """
    for base in _jusqu_au_depot(racine):
        for dossier in (".venv", "venv", "env"):
            for relatif in (("Scripts", "python.exe"), ("bin", "python")):
                chemin = base / dossier / Path(*relatif)
                if chemin.is_file():
                    return str(chemin)
    return sys.executable


def _jusqu_au_depot(dossier: Path) -> list[Path]:
    """Le dossier puis ses parents jusqu'à celui qui contient .git ; le dossier seul hors d'un dépôt."""
    lignee = [dossier, *dossier.parents]
    depot = next((i for i, d in enumerate(lignee) if (d / ".git").exists()), 0)
    return lignee[:depot + 1]


def module_python_disponible(python: str, module: str, racine: Path) -> bool:
    try:
        r = subprocess.run(
            [python, "-c", f"import importlib.util, sys; sys.exit(0 if importlib.util.find_spec({module!r}) else 1)"],
            cwd=racine, capture_output=True, timeout=30, env=environnement(), stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def commande_python(racine: Path, module: str, executable: Optional[str] = None) -> Optional[list[str]]:
    """``python -m module`` dans l'environnement du projet, sinon l'exécutable sur le PATH."""
    python = python_du_projet(racine)
    if module_python_disponible(python, module, racine):
        return [python, "-m", module]
    trouve = shutil.which(executable or module)
    return [trouve] if trouve else None


def relatif(racine: Path, chemin: str) -> Optional[str]:
    """Chemin relatif à la racine (séparateur « / »), ou None s'il est hors du projet."""
    if not chemin:
        return None
    p = Path(chemin)
    if not p.is_absolute():
        p = racine / p
    try:
        return p.resolve().relative_to(racine.resolve()).as_posix()
    except (ValueError, OSError):
        return None


@dataclass
class EchecTest:
    nom: str
    chemin: str  # fichier du test, relatif ; "" si inconnu
    ligne: int
    message: str


@dataclass
class ResultatTests:
    """Résultat d'une suite de tests, quel que soit l'outil (pytest, unittest, Vitest, Jest, node --test)."""

    lanceur: str
    total: int = 0
    echecs: list[EchecTest] = field(default_factory=list)
    erreur: str = ""  # la suite n'a pas pu tourner (délai, plantage, configuration)
    couverture: Optional[dict[str, tuple[int, int]]] = None  # chemin -> (lignes couvertes, lignes mesurées)
    source_couverture: str = ""

    @property
    def nb_echecs(self) -> int:
        return len(self.echecs)
