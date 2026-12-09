"""M. Modifiable à souhait, structure du code : M01 à M06 (phase 2). M07 à M12 : conception.py.

Toutes les mesures sont faites par Sendo lui-même (bibliothèque standard) : Python est lu avec ``ast``,
JavaScript et TypeScript après avoir vidé commentaires et chaînes (résultats « à vérifier »).
"""

from __future__ import annotations

import ast
import json
import re
from collections import Counter
from typing import Iterable

from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle

from .. import code, doublons, imports
from . import _exemples as _ex
from ._exemples import avec_outils as _avec_outils
from ._commun import cibles, pluriel, resumer, seuil, sources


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
# M01 · Fonction trop longue
# ---------------------------------------------------------------------------


def detecter_m01(projet: Projet) -> Iterable[Constat]:
    maximum = int(seuil("fonction_max_lignes"))
    longues = sorted((fn for fn in _fonctions(projet) if fn.longueur > maximum), key=lambda fn: -fn.longueur)
    elements = [(fn.chemin, fn.ligne, f"{fn.nom}, {fn.longueur} lignes") for fn in longues]
    yield from resumer(M01, elements, f"{pluriel(len(elements), 'fonction')} de plus de {maximum} lignes",
                       confiance=_confiance(fn.chemin for fn in longues))


RAPPORT_LONG = '"""Mise en forme d\'un rapport."""\n\n\ndef rapport(valeurs: list[int]) -> list[str]:\n    """Une ligne par valeur."""\n    lignes = []\n' + "".join(
    f"    lignes.append(f\"valeur {i} : {{valeurs[{i}]}}\")\n" for i in range(55)
) + "    return lignes\n"
RAPPORT_COURT = '''"""Mise en forme d'un rapport."""


def rapport(valeurs: list[int]) -> list[str]:
    """Une ligne par valeur."""
    return [f"valeur {i} : {v}" for i, v in enumerate(valeurs)]
'''

M01 = Regle(
    id="M01", titre="Fonction de plus de 50 lignes", gravite=Gravite.FAIBLE, owasp=(), methode="O",
    motif="longueur de chaque fonction et méthode (Python par ast, JavaScript et TypeScript par accolades)",
    conditions="code de l'application, hors tests ; seuil « fonction_max_lignes » réglable dans .sendo.json",
    correctif="découper en fonctions nommées selon leur rôle",
    exemple_vulnerable=_avec_outils(RAPPORT_LONG, "rapport", "rapport(list(range(55)))"),
    exemple_sain=_avec_outils(RAPPORT_COURT, "rapport", "rapport(list(range(55)))"),
    detecter=detecter_m01, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M02 · Fichier trop long
# ---------------------------------------------------------------------------


def detecter_m02(projet: Projet) -> Iterable[Constat]:
    maximum = int(seuil("fichier_max_lignes"))
    longs = sorted((f for f in cibles(projet) if len(f.lignes) > maximum), key=lambda f: -len(f.lignes))
    elements = [(f.chemin, 1, f"{len(f.lignes)} lignes") for f in longs]
    yield from resumer(M02, elements, f"{pluriel(len(elements), 'fichier')} de plus de {maximum} lignes",
                       confiance=Confiance.SURE)


MOTS_LONG = '"""Liste de mots."""\n\nMOTS = [\n' + "".join(f'    "mot{i}",\n' for i in range(410)) + "]\n"

M02 = Regle(
    id="M02", titre="Fichier de plus de 400 lignes", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="nombre de lignes de chaque fichier de code",
    conditions="code de l'application, hors tests ; seuil « fichier_max_lignes » réglable dans .sendo.json",
    correctif="découper en modules nommés selon leur rôle",
    exemple_vulnerable=_avec_outils(MOTS_LONG, "MOTS", "len(MOTS)"),
    exemple_sain=_avec_outils('"""Liste de mots."""\n\nMOTS = ["un", "deux", "trois"]\n', "MOTS", "len(MOTS)"),
    detecter=detecter_m02, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M03 · Complexité trop forte
# ---------------------------------------------------------------------------


def detecter_m03(projet: Projet) -> Iterable[Constat]:
    maximum, elevee = int(seuil("complexite_max")), int(seuil("complexite_elevee"))
    complexes = sorted((fn for fn in _fonctions(projet) if fn.complexite > maximum), key=lambda fn: -fn.complexite)
    if not complexes:
        return
    # La mesure JavaScript est approchée : seule une fonction Python (mesure exacte) rend le constat élevé.
    exactes = [fn for fn in complexes if fn.chemin.endswith(".py") and fn.complexite > elevee]
    gravite = Gravite.ELEVEE if exactes else Gravite.MOYENNE
    elements = [(fn.chemin, fn.ligne, f"{fn.nom}, complexité {fn.complexite}") for fn in complexes]
    au_dela = sum(fn.complexite > elevee for fn in complexes)
    precision = f", dont {au_dela} au-dessus de {elevee}" if au_dela else ""
    if au_dela and not exactes:
        precision += " (mesure approchée pour JavaScript)"
    yield from resumer(M03, elements, f"{pluriel(len(elements), 'fonction')} de complexité supérieure à {maximum}{precision}",
                       gravite=gravite, confiance=_confiance(fn.chemin for fn in complexes))


CATEGORIE_COMPLEXE = '''"""Catégories de clients."""


def categorie(points: int) -> str:
    """Catégorie selon les points de fidélité."""
''' + "".join(f"    if points < {(i + 1) * 10}:\n        return \"niveau {i}\"\n" for i in range(12)) + '    return "or"\n'
CATEGORIE_SIMPLE = '''"""Catégories de clients."""

PALIERS = [(10 * (i + 1), f"niveau {i}") for i in range(12)]


def categorie(points: int) -> str:
    """Catégorie selon les points de fidélité."""
    return next((nom for borne, nom in PALIERS if points < borne), "or")
'''

M03 = Regle(
    id="M03", titre="Complexité trop forte : au-dessus de 10 (moyenne), de 20 (élevée)", gravite=Gravite.MOYENNE, owasp=(), methode="O",
    motif="complexité cyclomatique : Python comme mccabe (ruff C901), JavaScript comme la règle complexity d'ESLint (approchée)",
    conditions="code de l'application, hors tests ; seuils réglables ; élevée seulement pour une mesure exacte (Python)",
    correctif="simplifier ou découper la fonction",
    exemple_vulnerable=_avec_outils(CATEGORIE_COMPLEXE, "categorie", "categorie(42)"),
    exemple_sain=_avec_outils(CATEGORIE_SIMPLE, "categorie", "categorie(42)"),
    detecter=detecter_m03, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M04 · Code dupliqué
# ---------------------------------------------------------------------------


def detecter_m04(projet: Projet) -> Iterable[Constat]:
    fichiers = {f.chemin: f.texte for f in sources(projet)}
    dupliquees, total, exemples = doublons.duplication(fichiers)
    if not total or not exemples:
        return
    taux = 100 * dupliquees / total
    maximum = seuil("duplication_max")
    if taux <= maximum:
        return
    elements = [(a, la, f"même bloc que {b}:{lb}") for a, la, b, lb in exemples]
    yield from resumer(M04, elements, f"{taux:.0f} % des lignes de code sont dupliquées (seuil {maximum:.0f} %, {dupliquees}/{total} lignes)",
                       confiance=Confiance.SURE)


BLOC_DUPLIQUE = '''    """Total TTC d'une liste de prix hors taxes."""
    total = 0.0
    for prix in prix_ht:
        if prix < 0:
            raise ValueError("prix négatif")
        total += prix * (1 + taux_tva / 100)
    arrondi = round(total, 2)
    return arrondi
'''

M04 = Regle(
    id="M04", titre="Code dupliqué au-delà de 5 % du projet", gravite=Gravite.MOYENNE, owasp=(), methode="O",
    motif="blocs de 6 lignes significatives identiques (espaces ignorés) entre fichiers ou dans un même fichier",
    conditions="code de l'application, hors tests ; seuil « duplication_max » réglable",
    correctif="extraire une fonction commune",
    exemple_vulnerable=_ex.projet({
        "facture.py": '"""Factures."""\n\n\ndef total_facture(prix_ht: list[float], taux_tva: float) -> float:\n' + BLOC_DUPLIQUE,
        "devis.py": '"""Devis."""\n\n\ndef total_devis(prix_ht: list[float], taux_tva: float) -> float:\n' + BLOC_DUPLIQUE,
        "main.py": '"""Point d\'entrée."""\n\nfrom devis import total_devis\nfrom facture import total_facture\n\n'
                   'print(total_facture([1.0], 20), total_devis([1.0], 20))\n',
    }),
    exemple_sain=_avec_outils('"""Prix."""\n\n\ndef total_ttc(prix_ht: list[float], taux_tva: float) -> float:\n' + BLOC_DUPLIQUE,
                              "total_ttc", "total_ttc([1.0], 20)"),
    detecter=detecter_m04, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M05 · Code mort
# ---------------------------------------------------------------------------

EXPORTS_DE_FRAMEWORK = {
    "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "load", "actions", "prerender", "ssr", "csr", "trailingSlash",
    "metadata", "generateMetadata", "generateStaticParams", "viewport", "config", "revalidate", "dynamic", "runtime",
    "middleware", "handler", "loader", "action", "meta", "links", "headers", "entries", "handle", "handleError",
    "getServerSideProps", "getStaticProps", "getStaticPaths", "fallback", "default",
}
NOMS_PYTHON_RESERVES = {"main", "setup", "teardown", "upgrade", "downgrade", "application", "app", "handler", "lambda_handler"}
EXPORT_JS = re.compile(r"^[ \t]*export\s+(?:async\s+)?(?:function\s*\*?|const|let|var|class)\s+([A-Za-z_$][\w$]*)", re.MULTILINE)
MOT = re.compile(r"[A-Za-z_$][\w$]*")
EXTENSIONS_TEXTE = (".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts", ".svelte", ".vue", ".astro", ".html",
                    ".toml", ".cfg", ".ini", ".json", ".yml", ".yaml", ".txt")


def _compteur_mots(projet: Projet) -> Counter:
    """Occurrences de chaque identifiant dans le code et la configuration (pas la documentation)."""
    compteur: Counter = Counter()
    for f in projet.fichiers:
        if f.nom.endswith(EXTENSIONS_TEXTE) or f.nom in {"Procfile", "Makefile", "Dockerfile"}:
            texte = code.nettoyer_js(f.texte) if f.chemin.endswith(code.EXTENSIONS_JS) else f.texte
            # Les chaînes JS sont vidées, mais un nom cité dans une chaîne (import dynamique) compte : on garde le brut aussi.
            compteur.update(set(MOT.findall(f.texte)) - set(MOT.findall(texte)))
            compteur.update(MOT.findall(texte))
    return compteur


def _entrees_js(projet: Projet) -> set[str]:
    """Fichiers d'entrée déclarés dans package.json (main, module, exports, bin) : leurs exports sont publics."""
    f = projet.fichier("package.json")
    if f is None:
        return set()
    try:
        donnees = json.loads(f.texte)
    except json.JSONDecodeError:
        return set()
    valeurs: list[str] = []

    def collecter(v: object) -> None:
        if isinstance(v, str):
            valeurs.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                collecter(x)
        elif isinstance(v, list):
            for x in v:
                collecter(x)

    for cle in ("main", "module", "exports", "bin", "types", "browser"):
        collecter(donnees.get(cle))
    return {v.removeprefix("./") for v in valeurs}


def _definitions_python(f: Fichier) -> list[tuple[str, int]]:
    arbre = f.ast
    if not isinstance(arbre, ast.Module):
        return []
    publics: set[str] = set()
    for n in arbre.body:
        if isinstance(n, ast.Assign) and any(isinstance(c, ast.Name) and c.id == "__all__" for c in n.targets):
            publics = {e.value for e in ast.walk(n.value) if isinstance(e, ast.Constant) and isinstance(e.value, str)}
    resultat = []
    for n in arbre.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if n.decorator_list or n.name in publics or n.name in NOMS_PYTHON_RESERVES or n.name.startswith("__"):
                continue
            resultat.append((n.name, n.lineno))
    return resultat


def _est_migration(chemin: str) -> bool:
    return bool(re.search(r"(^|/)(migrations?|versions|alembic)/", chemin))


def _dependances_inutilisees(projet: Projet) -> list[tuple[str, int, str]]:
    f = projet.fichier("package.json")
    if f is None:
        return []
    try:
        donnees = json.loads(f.texte)
    except json.JSONDecodeError:
        return []
    deps = donnees.get("dependencies")
    if not isinstance(deps, dict) or not deps:
        return []
    scripts = " ".join(str(v) for v in (donnees.get("scripts") or {}).values()) if isinstance(donnees.get("scripts"), dict) else ""
    autres = "\n".join(x.texte for x in projet.fichiers if x.chemin != "package.json" and not x.nom.endswith((".md", ".lock")))
    resultat = []
    for nom in deps:
        if nom.startswith("@types/"):
            continue
        cite = re.search(r"""['"`]""" + re.escape(nom) + r"""(?:/[^'"`]*)?['"`]""", autres)
        binaire = re.search(r"(?<![\w@/-])" + re.escape(nom.rsplit("/", 1)[-1]) + r"(?![\w-])", scripts)
        if not cite and not binaire:
            ligne = next((i for i, t in enumerate(f.lignes, 1) if f'"{nom}"' in t), 1)
            resultat.append(("package.json", ligne, f"dépendance {nom}"))
    return resultat


def detecter_m05(projet: Projet) -> Iterable[Constat]:
    mots = _compteur_mots(projet)
    entrees = _entrees_js(projet)
    elements: list[tuple[str, int, str]] = []
    for f in cibles(projet):
        if _est_migration(f.chemin):
            continue
        if f.est_python:
            for nom, ligne in _definitions_python(f):
                if mots[nom] <= 1:
                    elements.append((f.chemin, ligne, f"{nom} jamais utilisé"))
        elif f.chemin.endswith(code.EXTENSIONS_JS) and f.chemin not in entrees:
            for m in EXPORT_JS.finditer(f.texte):
                nom = m.group(1)
                if nom not in EXPORTS_DE_FRAMEWORK and mots[nom] <= 1:
                    elements.append((f.chemin, f.ligne_de(m.start()), f"export {nom} jamais importé"))
    elements += _dependances_inutilisees(projet)
    yield from resumer(M05, elements, f"{pluriel(len(elements), 'élément')} de code mort probable", confiance=Confiance.A_VERIFIER)


M05 = Regle(
    id="M05", titre="Code mort : fichiers, exports ou dépendances inutilisés", gravite=Gravite.FAIBLE, owasp=(), methode="O",
    motif="fonctions et classes Python de premier niveau, exports JavaScript et dépendances de package.json cités nulle part ailleurs",
    conditions="code de l'application ; pas les fonctions décorées, __all__, main, migrations ni fichiers d'entrée de package.json",
    correctif="supprimer après vérification (un appel par nom dynamique échappe à l'analyse)",
    exemple_vulnerable=_avec_outils(RAPPORT_COURT + '\n\ndef ancien_rapport(valeurs: list[int]) -> str:\n    """Plus utilisé."""\n'
                                    '    return ", ".join(map(str, valeurs))\n', "rapport", "rapport([1, 2])"),
    exemple_sain=_avec_outils(RAPPORT_COURT, "rapport", "rapport([1, 2])"),
    detecter=detecter_m05, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# M06 · Dépendances circulaires
# ---------------------------------------------------------------------------


def graphe_imports(projet: Projet) -> dict[str, list[str]]:
    fichiers = sources(projet)
    chemins = {f.chemin for f in fichiers}
    modules = {imports.module_python(c): c for c in chemins if c.endswith(".py")}
    graphe: dict[str, list[str]] = {}
    for f in fichiers:
        if f.est_python:
            liens = imports.imports_python(f.chemin, f.texte, modules)
        elif f.chemin.endswith(code.EXTENSIONS_JS):
            liens = imports.imports_js(f.chemin, f.texte, chemins)
        else:
            continue
        graphe[f.chemin] = sorted({c for c, _ in liens})
    return graphe


def detecter_m06(projet: Projet) -> Iterable[Constat]:
    composantes = imports.cycles(graphe_imports(projet))
    elements = [(c[0], 1, " → ".join(c + [c[0]])) for c in composantes]
    yield from resumer(M06, elements, f"{pluriel(len(elements), 'cycle')} d'imports entre modules",
                       confiance=_confiance(x for c in composantes for x in c))


M06 = Regle(
    id="M06", titre="Dépendances circulaires entre modules", gravite=Gravite.ELEVEE, owasp=(), methode="O",
    motif="cycles dans le graphe des imports de premier niveau (hors TYPE_CHECKING et imports de types TypeScript)",
    conditions="code de l'application",
    correctif="inverser ou extraire la dépendance commune",
    exemple_vulnerable=_ex.projet({
        "clients.py": '"""Clients."""\n\nimport commandes\n\n\ndef nom_client(n: int) -> str:\n    """Nom du client n."""\n'
                      '    return f"client {n} ({len(commandes.COMMANDES)} commandes)"\n',
        "commandes.py": '"""Commandes."""\n\nimport clients\n\nCOMMANDES = [1, 2]\n\n\ndef resume() -> str:\n    """Résumé."""\n'
                        '    return clients.nom_client(1)\n',
        "main.py": '"""Point d\'entrée."""\n\nimport commandes\n\nprint(commandes.resume())\n',
    }),
    exemple_sain=_ex.projet({
        "clients.py": '"""Clients."""\n\n\ndef nom_client(n: int, nb_commandes: int) -> str:\n    """Nom du client n."""\n'
                      '    return f"client {n} ({nb_commandes} commandes)"\n',
        "commandes.py": '"""Commandes."""\n\nimport clients\n\nCOMMANDES = [1, 2]\n\n\ndef resume() -> str:\n    """Résumé."""\n'
                        '    return clients.nom_client(1, len(COMMANDES))\n',
        "main.py": '"""Point d\'entrée."""\n\nimport commandes\n\nprint(commandes.resume())\n',
    }),
    detecter=detecter_m06, portee="projet", phase=2,
)


ACTIVES = [M01, M02, M03, M04, M05, M06]
