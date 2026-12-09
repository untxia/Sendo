"""``sendo init`` : démarrage d'un projet (réglages, type, evals/, intégration continue, consignes), pour validation.

Sendo montre d'abord ce qu'il créerait ; il n'écrit qu'avec ``--appliquer`` et n'écrase jamais un fichier
(plan commun du moteur : ``ikerle.installation``). Il ne lance ni installation ni réseau : 0 token.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ikerle.installation import COMPLETER, Ajout, Plan
from ikerle.modeles import Projet
from ikerle.moteur import Reglages, collecter

from . import code
from .mesures import TYPES_PROJET, est_test
from .regles import SENDO
from .regles._commun import appel_modele, est_serveur, sources
from .regles.livraison import integrations_continues

# Bibliothèque de base de données importée (jamais un simple mot dans un commentaire ou une chaîne).
BASE_PY = re.compile(r"^\s*(?:import|from)\s+(sqlite3|sqlalchemy|psycopg2?|asyncpg|pymongo|redis|mysql|peewee|supabase|django\.db)\b", re.M)
BASE_JS = re.compile(r"(?:\bfrom\s*|\brequire\(\s*|\bimport\(\s*)['\"](node:sqlite|better-sqlite3|sqlite3|pg|postgres|mysql2?|mongoose|"
                     r"mongodb|knex|drizzle-orm[^'\"]*|sequelize|typeorm|redis|ioredis|@prisma/client|@supabase/supabase-js)['\"]")
# Serveur de la bibliothèque standard (« ThreadingHTTPServer(("127.0.0.1", port), …) ») : compte pour deviner le type,
# pas pour les règles (les serveurs de démonstration et de test d'Ikerle et de Sendo en sont).
SERVEUR_STDLIB = re.compile(r"\b(?:Threading)?HTTPServer\s*\(\s*\(")
MARQUE_CLAUDE = "## Sendo"


@dataclass
class Devine:
    type: str
    raison: str


def deviner_type(projet: Projet) -> Devine:
    """Le type le plus probable, avec la raison ; ``--type`` le remplace."""
    fichiers = sources(projet)
    appels = [f.chemin for f in fichiers if appel_modele(f)]
    if appels:
        return Devine("agent", f"appel à un modèle dans {', '.join(appels[:2])}")
    serveurs = [f.chemin for f in fichiers if est_serveur(f) or (f.est_python and SERVEUR_STDLIB.search(code.sans_chaines_py(f.texte)))]
    bases = [f.chemin for f in fichiers if (BASE_PY if f.est_python else BASE_JS).search(f.texte)] if fichiers else []
    if serveurs or bases:
        return Devine("saas", f"{'serveur' if serveurs else 'base de données'} dans {(serveurs or bases)[0]}")
    pages = [c for c in projet.tous_les_chemins if c.endswith((".html", ".astro")) and "node_modules" not in c]
    if pages:
        return Devine("vitrine", f"{len(pages)} page{'s' if len(pages) > 1 else ''} sans serveur ni base de données")
    return Devine("prototype", "ni modèle, ni serveur, ni base de données, ni page trouvés")


def _paquet(racine: Path) -> dict:
    try:
        donnees = json.loads((racine / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return donnees if isinstance(donnees, dict) else {}


def _version_python(racine: Path) -> str:
    texte = (racine / "pyproject.toml").read_text(encoding="utf-8", errors="replace") if (racine / "pyproject.toml").is_file() else ""
    m = re.search(r"requires-python\s*=\s*['\"][^0-9]*3\.(\d+)", texte)
    return f"3.{max(int(m.group(1)), 11)}" if m else "3.11"


def etapes_tests(racine: Path, chemins: list[str]) -> tuple[list[str], Optional[str]]:
    """Étapes YAML qui installent et lancent les tests du projet ; (étapes, raison si rien n'est possible)."""
    tests = [c for c in chemins if est_test(c)]
    etapes: list[str] = []
    paquet = _paquet(racine)
    scripts = paquet.get("scripts") if isinstance(paquet.get("scripts"), dict) else {}
    script = str(scripts.get("test", ""))
    vrai_script = bool(script) and "no test specified" not in script
    if paquet and (vrai_script or any(c.endswith((".js", ".mjs", ".cjs", ".ts", ".mts", ".tsx", ".jsx")) for c in tests)):
        etapes += ["      - uses: actions/setup-node@v4", "        with:", "          node-version: lts/*",
                   f"      - run: {'npm ci' if (racine / 'package-lock.json').is_file() else 'npm install'}",
                   f"      - run: {'npm test' if vrai_script else 'node --test'}"]
    if any(c.endswith(".py") for c in tests):
        def lire(nom: str) -> str:
            return (racine / nom).read_text(encoding="utf-8", errors="replace") if (racine / nom).is_file() else ""
        exigences = lire("requirements.txt") + lire("requirements-dev.txt")
        pytest = "pytest" in exigences + lire("pyproject.toml") + lire("setup.cfg") or any(
            (racine / n).is_file() for n in ("conftest.py", "pytest.ini"))
        etapes += ["      - uses: actions/setup-python@v5", "        with:", f"          python-version: '{_version_python(racine)}'"]
        if (racine / "requirements.txt").is_file():
            etapes.append("      - run: pip install -r requirements.txt")
        elif (racine / "pyproject.toml").is_file() or (racine / "setup.py").is_file():
            etapes.append("      - run: pip install -e .")
        if pytest and "pytest" not in exigences:
            etapes.append("      - run: pip install pytest")
        etapes.append("      - run: python -m pytest" if pytest else "      - run: python -m unittest discover")
    if not etapes:
        return [], "aucun test trouvé : écrire d'abord les tests (Proba), puis relancer sendo init"
    return etapes, None


def workflow(racine: Path, chemins: list[str]) -> tuple[Optional[str], Optional[str]]:
    """Contenu de .github/workflows/tests.yml, ou la raison de ne pas le proposer."""
    ci = integrations_continues(racine)
    if any(ok for _, ok in ci):
        return None, f"intégration continue déjà en place ({', '.join(c for c, ok in ci if ok)})"
    if ci:
        return None, f"{', '.join(c for c, _ in ci)} existe mais ne lance pas les tests : à compléter à la main (S10)"
    etapes, raison = etapes_tests(racine, chemins)
    if not etapes:
        return None, raison
    texte = ["# Créé par sendo init : lance les tests à chaque push et pull request (S10).", "name: tests", "on:", "  push:",
             "  pull_request:", "permissions:", "  contents: read", "jobs:", "  tests:", "    runs-on: ubuntu-latest", "    timeout-minutes: 15",
             "    steps:", "      - uses: actions/checkout@v4", *etapes]
    return "\n".join(texte) + "\n", None


def reglages_json(type_: str) -> str:
    t = TYPES_PROJET[type_]
    return json.dumps({"type": type_, "echec_sur": t.echec_sur, "seuils": {}}, ensure_ascii=False, indent=2) + "\n"


EVALS_LISEZMOI = """# Questions de référence

Une ligne JSON par question dans `evals/<agent>.jsonl` : 10 à 20 au départ, une de plus à chaque bug trouvé.
Modèle : `sendo evals --exemple`. Les rejouer après chaque changement de prompt, de modèle ou d'outil : `sendo evals <agent>`.
Elles sont jugées par règles, sans IA (schéma, mots obligatoires ou interdits, outil appelé) ; `libre` seulement avec `--ia`.
"""


def section_claude(type_: str) -> str:
    t = TYPES_PROJET[type_]
    lignes = [MARQUE_CLAUDE, "",
              f"- Type de projet pour Sendo : {type_} ({t.nom} : {t.regle}). Réglages dans `.sendo.json`.",
              "- Avant de livrer : `sendo verifie` (0 token). Objectif : 80 ou plus sur Solide, Modifiable et Scalable.",
              "- Relire d'abord `sendo rapport --dernier` (une ligne par problème) au lieu de tout le code ; `sendo dette` pour la tendance."]
    if t.evals:
        lignes.append("- Après un changement de prompt, de modèle ou d'outil : `sendo evals` (questions de `evals/`).")
    if t.charge:
        lignes.append("- Avant une mise en ligne : `sendo charge --url http://localhost:<port>` (jamais la production d'un client sans accord écrit).")
    return "\n".join(lignes) + "\n"


def plan(racine: Path, type_: Optional[str] = None) -> tuple[Plan, Devine]:
    projet = collecter(racine, Reglages.charger(racine, SENDO), profil=SENDO)
    devine = deviner_type(projet)
    choisi = type_ or devine.type
    p = Plan(racine)
    p.ajouts.append(Ajout(".sendo.json", reglages_json(choisi), f"type « {choisi} », seuils par défaut (réglables)"))
    actuel = Reglages.charger(racine, SENDO).brut
    if (racine / ".sendo.json").is_file() and actuel.get("type") != choisi:
        p.remarques.append(f".sendo.json existe déjà et n'est pas modifié : y ajouter à la main « \"type\": \"{choisi}\" »"
                           + (f" (actuellement « {actuel.get('type')} »)" if actuel.get("type") else ""))
    if TYPES_PROJET[choisi].evals:
        p.ajouts.append(Ajout("evals/LISEZMOI.md", EVALS_LISEZMOI, "où écrire les questions de référence de l'agent (S12)"))
    contenu, raison = workflow(racine, projet.tous_les_chemins)
    if contenu:
        p.ajouts.append(Ajout(".github/workflows/tests.yml", contenu, "tests à chaque push et pull request (S10)"))
    elif raison:
        p.remarques.append(f"intégration continue : {raison}")
    p.ajouts.append(Ajout("CLAUDE.md", section_claude(choisi), "quand lancer Sendo, pour Claude Code et les agents de Buruzagi",
                          mode=COMPLETER, marque=MARQUE_CLAUDE, entete=f"# {racine.name}"))
    p.remarques.append("skill Claude Code (non installée par Sendo) : copier integrations/claude-code/skills/sendo "
                       "du dépôt sendo dans ~/.claude/skills/")
    return p, devine
