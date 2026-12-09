"""C. Scalable, la base de données : C01, C02 et C03 (phase 3). Le serveur : serveur.py ; les modèles : agents.py et cout_ia.py."""

from __future__ import annotations

import ast
import re
from typing import Iterable, Optional

from ikerle.analyse import texte_entre_parentheses
from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle

from .. import code, sql
from . import _exemples as _ex
from ._commun import cibles, est_serveur, pluriel, resumer

SQL_LECTURE = re.compile(r"^\s*(SELECT|WITH)\b", re.I)


def _sql_constantes(arbre: ast.AST) -> dict[str, str]:
    """Noms liés à une chaîne SQL (``REQUETE = "SELECT …"``) dans le module."""
    noms = {}
    for n in ast.walk(arbre):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for cible in n.targets:
                if isinstance(cible, ast.Name):
                    noms[cible.id] = n.value.value
    return noms


def _texte_sql(arg: ast.AST, constantes: dict[str, str]) -> Optional[str]:
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    if isinstance(arg, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "?" for v in arg.values)  # type: ignore[misc]
    if isinstance(arg, ast.Name):
        return constantes.get(arg.id)
    if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id == "text" and arg.args:
        return _texte_sql(arg.args[0], constantes)
    return None


def _lecture_python(n: ast.Call, constantes: dict[str, str]) -> Optional[str]:
    """Nom de la lecture en base faite par cet appel, ou None."""
    f = n.func
    if not isinstance(f, ast.Attribute):
        return None
    recepteur = ast.unparse(f.value)
    if f.attr == "execute" and n.args:
        sql_ = _texte_sql(n.args[0], constantes)
        if sql_ and SQL_LECTURE.match(sql_):
            return "requête SELECT"
        if isinstance(n.args[0], ast.Call) and ast.unparse(n.args[0].func).endswith("select"):
            return "select()"
    if recepteur.endswith(".objects") and f.attr in {"get", "filter", "exclude", "first", "last", "count", "exists", "all"}:
        return f"{recepteur}.{f.attr}()"
    if re.search(r"(session|db)$", recepteur, re.I) and f.attr in {"get", "query", "scalar", "scalars"}:
        return f"{recepteur}.{f.attr}()"
    if f.attr == "select" and isinstance(f.value, ast.Call) and isinstance(f.value.func, ast.Attribute) and f.value.func.attr == "table":
        return "supabase .table().select()"
    return None


def _corps_de_boucles(arbre: ast.AST) -> Iterable[ast.AST]:
    for n in ast.walk(arbre):
        if isinstance(n, (ast.For, ast.AsyncFor, ast.While)):
            yield from n.body
        elif isinstance(n, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            yield n.elt
            for g in n.generators:
                yield from g.ifs
        elif isinstance(n, ast.DictComp):
            yield n.key
            yield n.value


# ---------------------------------------------------------------------------
# C01 · Requête en base lancée dans une boucle (N+1)
# ---------------------------------------------------------------------------

LECTURE_JS = re.compile(
    r"\.prepare\(\s*[`'\"]\s*(SELECT|WITH)\b|\.query\(\s*[`'\"]\s*(SELECT|WITH)\b|\bsql\s*`\s*(SELECT|WITH)\b"
    r"|\.(findUnique|findFirst|findMany|findOne|findById|findAll|findByPk|countDocuments)\s*\("
    r"|\.from\(\s*['\"`]\w+['\"`]\s*\)\s*\.select\(", re.I)
PREPARE_LECTURE = re.compile(r"\b(\w+)\s*=\s*[\w.]+\.prepare\(\s*[`'\"]\s*(SELECT|WITH)\b", re.I)


def lectures_en_boucle(f: Fichier) -> list[tuple[int, str]]:
    if f.est_python:
        arbre = f.ast
        if arbre is None:
            return []
        constantes = _sql_constantes(arbre)
        vues: dict[int, tuple[int, str]] = {}
        for corps in _corps_de_boucles(arbre):
            for n in ast.walk(corps):
                if isinstance(n, ast.Call):
                    lecture = _lecture_python(n, constantes)
                    if lecture:
                        vues[id(n)] = (n.lineno, lecture)
        return sorted(set(vues.values()))
    if not f.est_js:
        return []
    propre = code.nettoyer_js(f.texte)
    preparees = {m.group(1) for m in PREPARE_LECTURE.finditer(f.texte)}
    motif_prepare = re.compile(rf"\b({'|'.join(map(re.escape, preparees))})\s*\.\s*(get|all|iterate)\s*\(") if preparees else None
    positions: dict[int, str] = {}
    for debut, fin, _ in code.boucles_js(propre):
        morceau = f.texte[debut:fin]
        for m in LECTURE_JS.finditer(morceau):
            positions[debut + m.start()] = "requête"
        if motif_prepare:
            for m in motif_prepare.finditer(propre[debut:fin]):
                positions[debut + m.start()] = f"{m.group(1)}.{m.group(2)}()"
    return sorted({(f.ligne_de(p), quoi) for p, quoi in positions.items()})


def detecter_c01(projet: Projet) -> Iterable[Constat]:
    elements = [(f.chemin, ligne, quoi) for f in cibles(projet) for ligne, quoi in lectures_en_boucle(f)]
    embarque = sql.sqlite_embarque(projet)
    phrase = f"{pluriel(len(elements), 'lecture')} en base dans une boucle"
    if embarque:
        phrase += " (SQLite embarqué : pas d'aller-retour réseau, coût moindre)"
    yield from resumer(C01, elements, phrase, gravite=Gravite.MOYENNE if embarque else None)


DEPOT = '''"""Commandes des clients."""

import psycopg


def commandes_par_client(base: psycopg.Connection, clients: list[int]) -> dict[int, list[str]]:
    """Références des commandes de chaque client."""
{corps}

if __name__ == "__main__":
    with psycopg.connect() as connexion:
        print(commandes_par_client(connexion, [1, 2]))
'''
EN_BOUCLE = '''    resultat = {}
    for client in clients:
        lignes = base.execute("SELECT reference FROM commandes WHERE client_id = %s", (client,)).fetchall()
        resultat[client] = [reference for (reference,) in lignes]
    return resultat
'''
GROUPEE = '''    resultat: dict[int, list[str]] = {client: [] for client in clients}
    lignes = base.execute("SELECT client_id, reference FROM commandes WHERE client_id = ANY(%s)", (clients,)).fetchall()
    for client, reference in lignes:
        resultat[client].append(reference)
    return resultat
'''

C01 = Regle(
    id="C01", titre="Requête en base lancée dans une boucle (N+1)", gravite=Gravite.ELEVEE, owasp=(), methode="R+IA",
    motif="execute(SELECT…), ORM (objects.get, session.query, findMany, findUnique…), supabase .from().select() "
          "ou requête préparée lancée dans le corps d'une boucle (for, while, map, forEach, compréhension)",
    conditions="code de l'application ; moyenne si la base est un SQLite embarqué (pas d'aller-retour réseau)",
    correctif="une seule requête groupée (IN, ANY, jointure) avant la boucle",
    exemple_vulnerable=_ex.projet({"depot.py": DEPOT.format(corps=EN_BOUCLE)}),
    exemple_sain=_ex.projet({"depot.py": DEPOT.format(corps=GROUPEE)}),
    detecter=detecter_c01, portee="projet", phase=3,
)


# ---------------------------------------------------------------------------
# C02 · Colonne filtrée ou jointe sans index
# ---------------------------------------------------------------------------


def detecter_c02(projet: Projet) -> Iterable[Constat]:
    tables = sql.schema_du_projet(projet)
    if not tables:
        return
    requetes = [r for f in cibles(projet) for r in sql.requetes(f)]
    elements = []
    for im in sql.index_manquants(requetes, tables):
        premiere = im.requetes[0]
        autres = f", {pluriel(len(im.requetes), 'requête')}" if len(im.requetes) > 1 else ""
        elements.append((premiere.chemin, premiere.ligne, f"{im.table}.{im.colonne}{autres} → {im.creation}"))
    confiance = Confiance.SURE if sql.sqlite_embarque(projet) else Confiance.A_VERIFIER
    yield from resumer(C02, elements, f"{pluriel(len(elements), 'index manquant')} (plan SQLite : la table est lue en entier)",
                       confiance=confiance)


SCHEMA = """CREATE TABLE clients (id INTEGER PRIMARY KEY, nom TEXT NOT NULL);
CREATE TABLE commandes (
  id INTEGER PRIMARY KEY,
  client_id INTEGER NOT NULL REFERENCES clients(id),
  reference TEXT NOT NULL
);
"""

C02 = Regle(
    id="C02", titre="Colonne filtrée ou jointe sans index", gravite=Gravite.MOYENNE, owasp=(), methode="O",
    motif="schéma relu (.sql, migrations, CREATE TABLE du code) et recréé dans SQLite en mémoire ; EXPLAIN QUERY PLAN de "
          "chaque requête : un index manquant est signalé seulement si l'ajouter supprime le parcours complet de la table",
    conditions="requêtes SQL écrites dans le code et chaînes Supabase ; colonnes à liste fermée de valeurs (CHECK IN, booléens) "
               "écartées ; sûre pour un SQLite embarqué, à vérifier pour Postgres (planificateur différent)",
    correctif="migration qui crée l'index proposé",
    exemple_vulnerable=_ex.projet({"schema.sql": SCHEMA, "depot.py": DEPOT.format(corps=GROUPEE)}),
    exemple_sain=_ex.projet({"schema.sql": SCHEMA + "CREATE INDEX commandes_client ON commandes (client_id);\n",
                             "depot.py": DEPOT.format(corps=GROUPEE)}),
    detecter=detecter_c02, portee="projet", phase=3,
)


# ---------------------------------------------------------------------------
# C03 · Liste renvoyée sans pagination ni limite
# ---------------------------------------------------------------------------

BORNE_SQL = re.compile(r"\b(LIMIT|FETCH\s+FIRST|TOP)\b|\bWHERE\b[^;]*?\b(\w+\.)?id\s*=", re.I)
AGREGAT_SEUL = re.compile(r"^\s*SELECT\s+(count|sum|avg|min|max|exists)\s*\(", re.I)
LISTE_JS = re.compile(r"\.prepare\(\s*([`'\"])(?P<a>.*?)\1\s*\)\s*\.all\(|\.query\(\s*([`'\"])(?P<b>.*?)\3", re.S)
BORNE_SUPABASE = re.compile(r"\.(range|limit|single|maybeSingle)\(|head:\s*true|\.eq\(\s*['\"`]id['\"`]")


def _sans_borne(sql_: str) -> bool:
    return bool(SQL_LECTURE.match(sql_)) and not BORNE_SQL.search(sql_) and not (AGREGAT_SEUL.match(sql_) and "GROUP BY" not in sql_.upper())


def listes_sans_limite(f: Fichier) -> list[tuple[int, str]]:
    trouvees = []
    if f.est_js:
        for m in LISTE_JS.finditer(f.texte):
            if _sans_borne(m.group("a") or m.group("b") or ""):
                trouvees.append((f.ligne_de(m.start()), "SELECT sans LIMIT"))
        propre = code.nettoyer_js(f.texte)
        for m in re.finditer(r"\.findMany\s*\(", propre):
            if "take" not in texte_entre_parentheses(f.texte, m.end() - 1, 2000):
                trouvees.append((f.ligne_de(m.start()), "findMany sans take"))
        for m in re.finditer(r"\.from\(\s*['\"`]\w+['\"`]\s*\)\s*\.select\(", f.texte):
            suite = f.texte[m.end():m.end() + 600]
            fin = re.search(r";|\n\s*\n", suite)
            if not BORNE_SUPABASE.search(suite[:fin.start()] if fin else suite):
                trouvees.append((f.ligne_de(m.start()), "select() sans range ni limit"))
    elif f.est_python and f.ast is not None:
        constantes = _sql_constantes(f.ast)
        for fonction in (n for n in ast.walk(f.ast) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            appels = [n for n in ast.walk(fonction) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
            tout_lire = any(a.func.attr == "fetchall" for a in appels)  # type: ignore[union-attr]
            for a in appels:
                attr = a.func.attr  # type: ignore[union-attr]
                if attr == "execute" and a.args and tout_lire:
                    sql_ = _texte_sql(a.args[0], constantes)
                    if sql_ and _sans_borne(sql_):
                        trouvees.append((a.lineno, "SELECT sans LIMIT"))
                elif attr == "all" and ast.unparse(a.func).endswith("objects.all") and "Paginator" not in f.texte:  # type: ignore[arg-type]
                    trouvees.append((a.lineno, "objects.all() sans découpage"))
    return sorted(set(trouvees))


def detecter_c03(projet: Projet) -> Iterable[Constat]:
    elements = [(f.chemin, ligne, quoi) for f in cibles(projet) if est_serveur(f) for ligne, quoi in listes_sans_limite(f)]
    yield from resumer(C03, elements, f"{pluriel(len(elements), 'liste')} renvoyée{'s' if len(elements) > 1 else ''} "
                       "par le serveur sans limite : la réponse grossit avec les données", confiance=Confiance.A_VERIFIER)


API = '''"""API des commandes."""

import psycopg
from fastapi import FastAPI

app = FastAPI()


@app.get("/commandes")
def commandes({parametres}) -> list[tuple[int, str]]:
    """Commandes, les plus récentes d'abord."""
    with psycopg.connect() as base:
        return base.execute("SELECT id, reference FROM commandes ORDER BY id DESC{limite}"{valeurs}).fetchall()
'''

C03 = Regle(
    id="C03", titre="Liste renvoyée sans pagination ni limite", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="dans un fichier serveur (route, createServer, FastAPI, Flask) : SELECT sans LIMIT lu en entier (.all(), fetchall), "
          "findMany sans take, supabase select() sans range ni limit, objects.all() sans découpage",
    conditions="fichiers serveur ; une recherche par id ou un agrégat (count, sum) n'est pas une liste",
    correctif="pagination (page ou curseur) et limite par défaut",
    exemple_vulnerable=_ex.projet({"api.py": API.format(parametres="", limite="", valeurs="")}),
    exemple_sain=_ex.projet({"api.py": API.format(parametres="page: int = 0", limite=" LIMIT 50 OFFSET %s", valeurs=", (page * 50,)")}),
    detecter=detecter_c03, portee="projet", phase=3,
)


ACTIVES = [C01, C02, C03]
