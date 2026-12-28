"""M. Modifiable à souhait, conception : M07 à M12 (phase 2) ; valeurs en dur, prompts, IA, couches, documentation, noms.

Toutes les mesures sont faites par Sendo lui-même (bibliothèque standard) : Python est lu avec ``ast``,
JavaScript et TypeScript après avoir vidé commentaires et chaînes (résultats « à vérifier »).
"""

from __future__ import annotations

import ast
import json
import re
from typing import Iterable

from ikerle.analyse import est_code_client
from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle
from ikerle.regles._prompts import est_fichier_prompt, prompts_systeme

from .. import code
from . import _exemples as _ex
from ._exemples import avec_outils as _avec_outils
from ._commun import appel_modele, cibles, pluriel, resumer, sources


def _confiance(chemins: Iterable[str]) -> Confiance:
    """Sûre si tout vient de Python (lu par ast), à vérifier dès qu'il y a du JavaScript."""
    return Confiance.SURE if all(c.endswith(".py") for c in chemins) else Confiance.A_VERIFIER


def _fonctions(projet: Projet) -> list[code.Fonction]:
    cache = projet.__dict__.get("_sendo_fonctions")
    if cache is None:
        cache = [fn for f in cibles(projet) for fn in code.fonctions(f.chemin, f.texte)]
        projet.__dict__["_sendo_fonctions"] = cache
    return cache




# ---------------------------------------------------------------------------
# M07 · Valeurs en dur
# ---------------------------------------------------------------------------

URL = re.compile(r"^https?://([^/\s:]+)[^\s]*$")
HOTES_TOLERES = re.compile(r"(^|\.)(localhost|127\.0\.0\.1|0\.0\.0\.0|example\.(com|org|net)|exemple\.(fr|com)|w3\.org|schema\.org|"
                           r"json-schema\.org|purl\.org|xmlns\.com|github\.com|githubusercontent\.com|python\.org|mozilla\.org|"
                           r"[\w-]+\.(example|test|invalid))$")  # domaines réservés aux exemples (RFC 2606)
MODELE = re.compile(r"^(claude-[\w.-]+|gpt-[\w.-]+|o[134](-mini|-pro)?(-[\w.-]+)?|gemini-[\w.-]+|mistral-[\w.-]+|(llama|qwen|phi|gemma|"
                    r"deepseek)[\w.-]*:[\w.-]+|text-embedding-[\w.-]+)$")
REPLI_ENV = re.compile(r"(os\.environ\.get|os\.getenv|environ\.get|process\.env|import\.meta\.env|Deno\.env|getenv|config\.get|settings\.)")
FICHIER_CONFIG = re.compile(r"(^|/)(config|configs|settings|constants?|conf|parametres|reglages)(/|[._-][\w.-]*$|\.\w+$)", re.IGNORECASE)
LITTERAL_JS = re.compile(r"""(['"`])((?:https?://|claude-|gpt-|gemini-|mistral-|o[134]\b|llama|qwen|text-embedding-)[^'"`\s]*)\1""")


def _litteraux(f: Fichier) -> Iterable[tuple[int, str]]:
    if f.est_python:
        arbre = f.ast
        if arbre is None:
            return
        documentation = {id(n.body[0].value) for n in ast.walk(arbre)
                         if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                         and n.body and isinstance(n.body[0], ast.Expr)}
        for n in ast.walk(arbre):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in documentation:
                yield n.lineno, n.value
    elif f.chemin.endswith(code.EXTENSIONS_JS):
        propre = code.nettoyer_js(f.texte)
        for m in LITTERAL_JS.finditer(f.texte):
            if propre[m.start()] == m.group(1):  # pas dans un commentaire
                yield f.ligne_de(m.start()), m.group(2)


def detecter_m07(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in cibles(projet):
        if FICHIER_CONFIG.search(f.chemin):
            continue
        for ligne, valeur in _litteraux(f):
            texte_ligne = f.lignes[ligne - 1] if 0 < ligne <= len(f.lignes) else ""
            if REPLI_ENV.search(texte_ligne):
                continue  # valeur par défaut d'une variable d'environnement : déjà configurable
            url = URL.match(valeur)
            if url and not HOTES_TOLERES.search(url.group(1).lower()):
                elements.append((f.chemin, ligne, f"URL {valeur[:60]}"))
            elif MODELE.match(valeur):
                elements.append((f.chemin, ligne, f"modèle {valeur}"))
    yield from resumer(M07, elements, f"{pluriel(len(elements), 'valeur')} en dur dans le code (URL de service, nom de modèle)",
                       confiance=Confiance.A_VERIFIER)


M07 = Regle(
    id="M07", titre="Valeurs en dur (URL, prix, seuils, noms de modèles) au lieu d'une configuration", gravite=Gravite.MOYENNE, owasp=(),
    methode="R",
    motif="chaînes qui sont une URL de service ou un nom de modèle IA, hors fichiers de configuration et valeurs par défaut d'environnement",
    conditions="code de l'application ; prix et seuils ne sont pas encore repérés",
    correctif="les déplacer dans un fichier de configuration ou une variable d'environnement",
    exemple_vulnerable=_avec_outils('"""Client du service de devis."""\n\nURL_DEVIS = "https://api.devis-rapide.fr/v1/devis"\n'
                                    'MODELE = "claude-haiku-4-5"\n\n\ndef cible() -> str:\n    """Adresse et modèle utilisés."""\n'
                                    '    return f"{URL_DEVIS} ({MODELE})"\n', "cible", "cible()"),
    exemple_sain=_avec_outils('"""Client du service de devis."""\n\nimport os\n\nURL_DEVIS = os.environ.get("URL_DEVIS", '
                              '"https://api.devis-rapide.fr/v1/devis")\nMODELE = os.environ.get("MODELE", "claude-haiku-4-5")\n\n\n'
                              'def cible() -> str:\n    """Adresse et modèle utilisés."""\n    return f"{URL_DEVIS} ({MODELE})"\n',
                              "cible", "cible()"),
    detecter=detecter_m07, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M08 · Prompts au milieu du code
# ---------------------------------------------------------------------------

LONGUEUR_PROMPT = 200


def detecter_m08(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in cibles(projet):
        if est_fichier_prompt(f):
            continue
        for p in prompts_systeme(f):
            if len(p.texte.strip()) >= LONGUEUR_PROMPT:
                elements.append((f.chemin, p.ligne, f"prompt de {len(p.texte.strip())} caractères"))
    yield from resumer(M08, elements, f"{pluriel(len(elements), 'prompt')} écrit{'s' if len(elements) > 1 else ''} dans le code",
                       confiance=Confiance.SURE)


PROMPT = ("Tu es l'assistant d'un artisan. Tu réponds en français, poliment et brièvement. Tu ne promets jamais de date "
          "d'intervention sans l'accord de l'artisan. Si la demande sort du cadre des devis et des rendez-vous, tu proposes "
          "de transmettre le message.")

M08 = Regle(
    id="M08", titre="Prompts écrits au milieu du code au lieu de fichiers versionnés", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="prompt système de plus de 200 caractères dans une variable system/instructions ou un message role: system",
    conditions="code de l'application",
    correctif="les sortir dans prompts/*.md et les lire au démarrage",
    exemple_vulnerable=_avec_outils(f'"""Agent de l\'artisan."""\n\nSYSTEME = "{PROMPT}"\n\n\ndef consignes() -> str:\n'
                                    '    """Prompt système de l\'agent."""\n    return SYSTEME\n', "consignes", "consignes()"),
    exemple_sain=_avec_outils('"""Agent de l\'artisan."""\n\nfrom pathlib import Path\n\n\ndef consignes() -> str:\n'
                              '    """Prompt système de l\'agent, versionné dans prompts/."""\n'
                              '    return (Path(__file__).parent / "prompts" / "systeme.md").read_text(encoding="utf-8")\n',
                              "consignes", "consignes()", **{"prompts/systeme.md": PROMPT + "\n"}),
    detecter=detecter_m08, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M09 · Fournisseur IA appelé à plusieurs endroits
# ---------------------------------------------------------------------------


def detecter_m09(projet: Projet) -> Iterable[Constat]:
    appels = []
    for f in sources(projet):
        ligne = appel_modele(f)
        if ligne is not None:
            appels.append((f.chemin, ligne, ""))
    if len(appels) < 2:
        return
    yield from resumer(M09, appels, f"le modèle est appelé directement depuis {len(appels)} fichiers", confiance=Confiance.A_VERIFIER)


APPEL_IA = ('    reponse = client.messages.create(model=os.environ["MODELE"], max_tokens=300, '
            'messages=[{{"role": "user", "content": {contenu}}}])\n    return reponse.content[0].text\n')
CLIENT_IA = '"""Point d\'appel unique au modèle."""\n\nimport os\n\nimport anthropic\n\nclient = anthropic.Anthropic()\n\n\n' \
            'def demander(question: str) -> str:\n    """Réponse du modèle à une question."""\n' + APPEL_IA.format(contenu="question")

M09 = Regle(
    id="M09", titre="Fournisseur IA appelé à plusieurs endroits : changer de modèle oblige à tout modifier", gravite=Gravite.MOYENNE,
    owasp=(), methode="R",
    motif="appels directs à un SDK ou une API de modèle (messages.create, generateText, ollama.chat…) dans plus d'un fichier",
    conditions="code de l'application",
    correctif="un seul point d'appel (ia/client), le modèle choisi dans la configuration",
    exemple_vulnerable=_ex.projet({
        "devis.py": CLIENT_IA.replace("demander", "devis"),
        "resume.py": CLIENT_IA.replace("demander", "resume"),
        "main.py": '"""Point d\'entrée."""\n\nfrom devis import devis\nfrom resume import resume\n\nprint(devis("toit"), resume("toit"))\n',
    }),
    exemple_sain=_ex.projet({
        "ia.py": CLIENT_IA,
        "main.py": '"""Point d\'entrée."""\n\nfrom ia import demander\n\nprint(demander("devis pour un toit"))\n',
    }),
    detecter=detecter_m09, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M10 · Accès à la base depuis l'interface
# ---------------------------------------------------------------------------

ACCES_BASE = re.compile(
    r"(\bprisma\.\w+\.(?:find\w*|create\w*|update\w*|delete\w*|upsert|count|aggregate)\s*\(|new\s+PrismaClient\b"
    r"|\.from\(\s*['\"`][\w.-]+['\"`]\s*\)\s*\.(?:select|insert|update|delete|upsert)\s*\("
    r"|\bdb\.(?:query|select|insert|update|delete|execute|collection)\s*\(|\bknex\s*\(\s*['\"`]|\bmongoose\.(?:connect|model)\s*\("
    r"|\bpool\.query\s*\(|\bsql`)"
)


def detecter_m10(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in cibles(projet):
        if est_code_client(f):
            propre = code.nettoyer_js(f.texte)
            m = next((m for m in ACCES_BASE.finditer(f.texte) if propre[m.start()] == f.texte[m.start()]), None)  # hors commentaires
            if m:
                elements.append((f.chemin, f.ligne_de(m.start()), m.group(0).strip()[:40]))
    yield from resumer(M10, elements, f"{pluriel(len(elements), 'composant')} d'interface qui accède{'nt' if len(elements) > 1 else ''} "
                       "directement à la base", confiance=Confiance.A_VERIFIER)


M10 = Regle(
    id="M10", titre="Couches mélangées : accès à la base de données depuis les composants d'interface", gravite=Gravite.MOYENNE, owasp=(),
    methode="R+IA",
    motif="requêtes Prisma, Supabase, SQL, knex ou mongoose dans un composant envoyé au navigateur",
    conditions="code client (composants, .jsx/.tsx/.svelte/.vue, « use client »)",
    correctif="accès aux données regroupé dans une couche dédiée côté serveur",
    exemple_vulnerable=_ex.projet({"components/Clients.jsx": "import { supabase } from '../lib/supabase';\n\n"
                                   "export default async function Clients() {\n"
                                   "  const { data } = await supabase.from('clients').select('*');\n"
                                   "  return <ul>{data.map((c) => <li key={c.id}>{c.nom}</li>)}</ul>;\n}\n"}),
    exemple_sain=_ex.projet({"components/Clients.jsx": "export default function Clients({ clients }) {\n"
                             "  return <ul>{clients.map((c) => <li key={c.id}>{c.nom}</li>)}</ul>;\n}\n"}),
    detecter=detecter_m10, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M11 · Documentation absente ou périmée
# ---------------------------------------------------------------------------

COMMANDE_NPM = re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+run\s+([\w:.-]+)|\bnpm\s+(test|start)\b")
COMMANDE_FICHIER = re.compile(r"\b(?:node|python3?|py|deno\s+run|tsx|ts-node|bash|sh)\s+(?:-[\w-]+\s+)*((?:\./)?[\w./-]+\.(?:m?js|cjs|ts|py|sh))\b")


def _scripts_npm(projet: Projet) -> dict:
    """Scripts de tous les package.json : la documentation peut citer « cd server && npm test »."""
    scripts: dict = {}
    for chemin in projet.tous_les_chemins:
        paquet = projet.fichier(chemin) if chemin.rsplit("/", 1)[-1] == "package.json" else None
        if paquet is None:
            continue
        try:
            trouves = json.loads(paquet.texte).get("scripts")
        except (json.JSONDecodeError, AttributeError):
            continue
        if isinstance(trouves, dict):
            scripts.update(trouves)
    return scripts


def _commandes_perimees(projet: Projet, doc: Fichier, scripts: dict) -> list[tuple[str, int, str]]:
    resultat = []
    for i, ligne in enumerate(doc.lignes, 1):
        for m in COMMANDE_NPM.finditer(ligne):
            script = m.group(1) or m.group(2)
            if script not in scripts and not (script == "start" and (projet.racine / "server.js").is_file()):
                resultat.append((doc.chemin, i, f"« {m.group(0)} » : script absent de package.json"))
        for m in COMMANDE_FICHIER.finditer(ligne):
            chemin = m.group(1).removeprefix("./")
            if "<" in chemin or "*" in chemin:
                continue
            if not (projet.racine / chemin).is_file():
                resultat.append((doc.chemin, i, f"« {m.group(0)} » : {chemin} n'existe pas"))
    return resultat


def detecter_m11(projet: Projet) -> Iterable[Constat]:
    noms = {c.lower(): c for c in projet.tous_les_chemins if "/" not in c}
    elements: list[tuple[str, int, str]] = []
    readme = next((noms[n] for n in ("readme.md", "readme", "readme.rst", "readme.txt", "lisezmoi.md") if n in noms), None)
    manifeste = next((n for n in ("package.json", "pyproject.toml", "setup.py", "requirements.txt") if n in noms), readme or ".")
    claude = noms.get("claude.md")
    if readme is None:
        elements.append((manifeste, 1, "README absent"))
    if claude is None:
        elements.append((manifeste, 1, "CLAUDE.md absent (consignes pour Claude Code)"))
    scripts = _scripts_npm(projet)
    for chemin in (readme, claude):
        doc = projet.fichier(chemin) if chemin else None
        if doc is not None:
            elements += _commandes_perimees(projet, doc, scripts)
    yield from resumer(M11, elements, f"documentation à compléter ou à mettre à jour ({pluriel(len(elements), 'point')})",
                       confiance=Confiance.SURE)


M11 = Regle(
    id="M11", titre="README ou CLAUDE.md absent, ou qui cite des commandes qui n'existent plus", gravite=Gravite.FAIBLE, owasp=(), methode="R",
    motif="README et CLAUDE.md à la racine ; « npm run x » sans script x, « node f.js » ou « python f.py » vers un fichier absent",
    conditions="tout projet",
    correctif="mettre la documentation à jour",
    exemple_vulnerable=_ex.projet({"README.md": _ex.README + "\nPour lancer : `python scripts/lancer.py`.\n"}, retirer=("CLAUDE.md",)),
    exemple_sain=_ex.projet(),
    detecter=detecter_m11, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M12 · Conventions de nommage mélangées
# ---------------------------------------------------------------------------

CAMEL = re.compile(r"^[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+$")
SNAKE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")
METHODES_IMPOSEES = {"setUp", "tearDown", "setUpClass", "tearDownClass", "setUpModule", "tearDownModule", "asyncSetUp",
                     "asyncTearDown", "addCleanup", "doCleanups", "shortDescription", "maxDiff", "emptyline", "connectionMade",
                     "dataReceived", "toJSON", "toString", "valueOf"}
FONCTION_JS = re.compile(r"\bfunction\s+([A-Za-z_$][\w$]*)|\b(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|\w+)\s*=>")


def detecter_m12(projet: Projet) -> Iterable[Constat]:
    elements: list[tuple[str, int, str]] = []
    py: dict[str, list[tuple[str, int, str]]] = {"camel": [], "snake": []}
    js: dict[str, list[tuple[str, int, str]]] = {"camel": [], "snake": []}
    for f in cibles(projet):
        if f.est_python and f.ast is not None:
            for n in ast.walk(f.ast):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name not in METHODES_IMPOSEES:
                    genre = "camel" if CAMEL.match(n.name) else "snake" if SNAKE.match(n.name) else None
                    if genre:
                        py[genre].append((f.chemin, n.lineno, n.name))
        elif f.chemin.endswith(code.EXTENSIONS_JS):
            propre = code.nettoyer_js(f.texte)
            for m in FONCTION_JS.finditer(propre):
                nom = m.group(1) or m.group(2)
                genre = "camel" if CAMEL.match(nom) else "snake" if SNAKE.match(nom) else None
                if genre and nom not in METHODES_IMPOSEES:
                    js[genre].append((f.chemin, f.ligne_de(m.start()), nom))
    if py["camel"] and py["snake"]:
        elements += [(c, ligne, f"{nom} en camelCase (Python : snake_case)") for c, ligne, nom in py["camel"]]
    if js["camel"] and js["snake"]:
        minorite = "snake" if len(js["snake"]) <= len(js["camel"]) else "camel"
        majorite = "camelCase" if minorite == "snake" else "snake_case"
        elements += [(c, ligne, f"{nom} (le reste du code JavaScript est en {majorite})") for c, ligne, nom in js[minorite]]
    yield from resumer(M12, elements, f"{pluriel(len(elements), 'nom')} hors de la convention du projet",
                       confiance=_confiance(e[0] for e in elements))


M12 = Regle(
    id="M12", titre="Conventions de nommage mélangées dans un même projet", gravite=Gravite.FAIBLE, owasp=(), methode="O",
    motif="fonctions Python en camelCase à côté de snake_case ; fonctions JavaScript dans la convention minoritaire",
    conditions="code de l'application ; pas les méthodes imposées (setUp, tearDown, toJSON…)",
    correctif="choisir une convention et s'y tenir",
    exemple_vulnerable=_avec_outils('"""Calculs de prix."""\n\n\ndef prix_ttc(ht: float) -> float:\n    """Prix TTC."""\n'
                                    '    return ht * 1.2\n\n\ndef prixRemise(ht: float) -> float:\n    """Prix remisé."""\n'
                                    '    return prix_ttc(ht) * 0.9\n', "prixRemise", "prixRemise(10)"),
    exemple_sain=_avec_outils('"""Calculs de prix."""\n\n\ndef prix_ttc(ht: float) -> float:\n    """Prix TTC."""\n'
                              '    return ht * 1.2\n\n\ndef prix_remise(ht: float) -> float:\n    """Prix remisé."""\n'
                              '    return prix_ttc(ht) * 0.9\n', "prix_remise", "prix_remise(10)"),
    detecter=detecter_m12, portee="projet", phase=2,
)


ACTIVES = [M07, M08, M09, M10, M11, M12]
