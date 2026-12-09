"""Requêtes SQL du projet et index manquants, sans base réelle.

Sendo relit le schéma (fichiers .sql, migrations, chaînes « CREATE TABLE » du code), le recrée dans une
base SQLite en mémoire, puis demande à SQLite le plan de chaque requête (``EXPLAIN QUERY PLAN``). Une table
parcourue en entier alors qu'une de ses colonnes est filtrée ou jointe est un index manquant si, et seulement
si, ajouter un index sur cette colonne supprime le parcours complet : la preuve vient du moteur, pas d'une
supposition.
"""

from __future__ import annotations

import ast
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Iterable, Optional

from ikerle.modeles import Fichier, Projet

from . import code

DEBUT_REQUETE = re.compile(r"^\s*(SELECT|WITH|UPDATE|DELETE)\b", re.I)
DDL = re.compile(r"\b(CREATE\s+(TABLE|UNIQUE\s+INDEX|INDEX)|ALTER\s+TABLE)\b", re.I)
SQLITE_EMBARQUE = re.compile(r"node:sqlite|better-sqlite3|bun:sqlite|\bimport sqlite3\b|\bsqlite3\.connect\(|\bfrom ['\"]sqlite3?['\"]|aiosqlite")


@dataclass
class Requete:
    chemin: str
    ligne: int
    texte: str  # SQL, paramètres remplacés par 1


@dataclass
class Table:
    nom: str
    colonnes: list[str] = field(default_factory=list)
    cle: list[str] = field(default_factory=list)
    uniques: list[list[str]] = field(default_factory=list)
    index: list[list[str]] = field(default_factory=list)
    peu_de_valeurs: set[str] = field(default_factory=set)  # statut à liste fermée, booléen : un index y sert peu
    references: set[str] = field(default_factory=set)  # clés étrangères

    def ajouter(self, colonne: str) -> None:
        if colonne.lower() not in {c.lower() for c in self.colonnes}:
            self.colonnes.append(colonne)

    def indexees(self) -> set[str]:
        """Colonnes en tête d'un index (clé primaire, contrainte unique ou index)."""
        return {groupe[0].lower() for groupe in [self.cle, *self.uniques, *self.index] if groupe}


@dataclass
class IndexManquant:
    table: str
    colonne: str
    requetes: list[Requete]

    @property
    def creation(self) -> str:
        return f"CREATE INDEX idx_{self.table}_{self.colonne} ON {self.table} ({self.colonne});"


# ---------------------------------------------------------------------------
# Chaînes du code
# ---------------------------------------------------------------------------


def chaines(f: Fichier) -> list[tuple[int, str]]:
    """(ligne, texte) de chaque chaîne du fichier ; les morceaux interpolés deviennent « ? »."""
    if f.est_python:
        arbre = f.ast
        if arbre is None:
            return []
        dans_fstring = {id(v) for n in ast.walk(arbre) if isinstance(n, ast.JoinedStr) for v in n.values}
        resultat = []
        for n in ast.walk(arbre):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in dans_fstring:
                resultat.append((n.lineno, n.value))
            elif isinstance(n, ast.JoinedStr):
                morceaux = [v.value if isinstance(v, ast.Constant) else "?" for v in n.values]
                resultat.append((n.lineno, "".join(str(m) for m in morceaux)))
        return resultat
    if f.est_js:
        return code.chaines_js(f.texte)
    return []


# ---------------------------------------------------------------------------
# Requêtes
# ---------------------------------------------------------------------------

_PARAMETRES = re.compile(r"\?\d*|\$\d+|(?<![:\w]):[A-Za-z_]\w*|(?<![\w@])@[A-Za-z_]\w*|%\(\w+\)s|%s")
_SUPABASE = re.compile(r"\.from\(\s*['\"`](\w+)['\"`]\s*\)")
_FILTRES_SUPABASE = re.compile(r"\.(eq|neq|gt|gte|lt|lte|in|is|like|ilike)\(\s*['\"`](\w+)['\"`]")
_OPERATEURS = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "like": "LIKE", "ilike": "LIKE", "is": "IS"}


def normaliser(sql: str) -> str:
    """SQL lisible par SQLite : casts Postgres retirés, paramètres remplacés par 1."""
    sql = re.sub(r"::\w+(\[\])?", "", sql)
    sql = re.sub(r"\bILIKE\b", "LIKE", sql, flags=re.I)
    sql = re.sub(r"=\s*ANY\s*\(\s*([^)]*)\)", r"IN (\1)", sql, flags=re.I)
    sql = re.sub(r"\bnow\(\)", "CURRENT_TIMESTAMP", sql, flags=re.I)
    sql = re.sub(r"\b(public|auth|storage)\.", "", sql)
    return _PARAMETRES.sub("1", sql).strip().rstrip(";")


def requetes(f: Fichier) -> list[Requete]:
    """Requêtes de lecture ou de modification écrites dans le fichier (SQL ou chaîne Supabase)."""
    trouvees = [Requete(f.chemin, ligne, normaliser(t)) for ligne, t in chaines(f) if DEBUT_REQUETE.match(t) and " " in t.strip()]
    if f.est_js or f.est_python:
        trouvees += _requetes_supabase(f)
    return trouvees


def _requetes_supabase(f: Fichier) -> list[Requete]:
    """``supabase.from('t').select().eq('col', v)`` devient ``SELECT * FROM t WHERE col = 1``."""
    resultat = []
    texte = f.texte
    motif = _SUPABASE if f.est_js else re.compile(r"\.table\(\s*['\"](\w+)['\"]\s*\)")
    for m in motif.finditer(texte):
        suite = texte[m.end():m.end() + 600]
        fin = re.search(r";|\n\s*\n|\.from\(|\.table\(", suite)
        suite = suite[:fin.start()] if fin else suite
        conditions = [f"{col} {_OPERATEURS.get(op, '=')} 1" if op != "in" else f"{col} IN (1)" for op, col in _FILTRES_SUPABASE.findall(suite)]
        if not conditions:
            continue
        verbe = "DELETE FROM" if ".delete(" in suite else ("UPDATE" if ".update(" in suite else "SELECT * FROM")
        affectation = " SET id = id" if verbe == "UPDATE" else ""
        sql = f"{verbe} {m.group(1)}{affectation} WHERE {' AND '.join(conditions)}"
        resultat.append(Requete(f.chemin, texte.count("\n", 0, m.start()) + 1, sql))
    return resultat


# ---------------------------------------------------------------------------
# Schéma
# ---------------------------------------------------------------------------

_NOM = r"[\w.\"`\[\]]+"
_CREATE_TABLE = re.compile(rf"CREATE\s+(?:TEMP\w*\s+|UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?({_NOM})\s*\(", re.I)
_CREATE_INDEX = re.compile(
    rf"CREATE\s+(UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(?:{_NOM}\s+)?ON\s+(?:ONLY\s+)?({_NOM})\s*(?:USING\s+\w+\s*)?\(", re.I)
_ALTER = re.compile(rf"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?({_NOM})\s+(.*?)(?:;|$)", re.I | re.S)
_MOTS_CONTRAINTE = {"constraint", "primary", "unique", "foreign", "check", "exclude", "key", "index", "like"}


def _nom(brut: str) -> str:
    return brut.strip().strip("\"`[]").split(".")[-1].strip("\"`[]").lower()


def _entre_parentheses(texte: str, debut: int) -> str:
    """Contenu de la parenthèse ouverte juste avant ``debut``."""
    profondeur, i = 1, debut
    while i < len(texte) and profondeur:
        profondeur += {"(": 1, ")": -1}.get(texte[i], 0)
        i += 1
    return texte[debut:i - 1]


def _morceaux(liste: str) -> list[str]:
    """Découpe aux virgules de premier niveau."""
    morceaux, profondeur, courant = [], 0, []
    for c in liste:
        if c == "," and profondeur == 0:
            morceaux.append("".join(courant))
            courant = []
            continue
        profondeur += {"(": 1, ")": -1}.get(c, 0)
        courant.append(c)
    morceaux.append("".join(courant))
    return [m.strip() for m in morceaux if m.strip()]


def _colonnes(liste: str) -> list[str]:
    """Colonnes simples d'une liste « (a, b DESC) » ; vide si une expression s'y trouve."""
    colonnes = []
    for m in _morceaux(liste):
        if "(" in m:
            return []
        colonnes.append(_nom(m.split()[0]))
    return colonnes


def lire_schema(textes: Iterable[str]) -> dict[str, Table]:
    tables: dict[str, Table] = {}
    for texte in textes:
        texte = re.sub(r"--[^\n]*", "", texte)
        for m in _CREATE_TABLE.finditer(texte):
            table = tables.setdefault(_nom(m.group(1)), Table(_nom(m.group(1))))
            for morceau in _morceaux(_entre_parentheses(texte, m.end())):
                _lire_morceau(table, morceau)
        for m in _CREATE_INDEX.finditer(texte):
            table = tables.get(_nom(m.group(2)))
            colonnes = _colonnes(_entre_parentheses(texte, m.end()))
            if table and colonnes:
                (table.uniques if m.group(1) else table.index).append(colonnes)
        for m in _ALTER.finditer(texte):
            table = tables.get(_nom(m.group(1)))
            if table:
                for action in _morceaux(m.group(2)):
                    _lire_alter(table, action)
    return tables


def _lire_morceau(table: Table, morceau: str) -> None:
    mots = morceau.split()
    debut = re.match(r"[\"`\[]?\w+", morceau)
    premier = debut.group(0).lower().strip("\"`[") if debut else ""
    if premier in _MOTS_CONTRAINTE:
        if premier == "foreign":
            p = morceau.find("(")
            table.references.update(_colonnes(_entre_parentheses(morceau, p + 1)) if p >= 0 else [])
            return
        bas = morceau.lower()
        p = morceau.find("(")
        colonnes = _colonnes(_entre_parentheses(morceau, p + 1)) if p >= 0 else []
        if colonnes and re.search(r"\bprimary\s+key\b", bas):
            table.cle = colonnes
        elif colonnes and re.search(r"\bunique\b", bas) and not bas.startswith("check"):
            table.uniques.append(colonnes)
        return
    colonne = _nom(mots[0])
    table.ajouter(colonne)
    complet = " ".join(mots[1:]).lower()
    if (re.search(rf"\bcheck\s*\(\s*\"?{re.escape(colonne)}\"?\s+in\s*\(", complet) or re.match(r"bool", complet)
            or re.match(r"(int|integer|smallint|tinyint)\b.*\bdefault\s+\(?[01]\b", complet)):
        table.peu_de_valeurs.add(colonne)
    if re.search(r"\breferences\b", complet):
        table.references.add(colonne)
    reste = re.sub(r"\bcheck\s*\(.*", "", complet)
    if re.search(r"\bprimary\s+key\b", reste):
        table.cle = [colonne]
    elif re.search(r"\bunique\b", reste):
        table.uniques.append([colonne])


def _lire_alter(table: Table, action: str) -> None:
    m = re.match(r"ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(.*)", action, re.I | re.S)
    if not m:
        return
    corps = m.group(1).strip()
    if re.match(r"(CONSTRAINT\s+\S+\s+)?(PRIMARY\s+KEY|UNIQUE)\b", corps, re.I):
        _lire_morceau(table, re.sub(r"^CONSTRAINT\s+\S+\s+", "", corps, flags=re.I))
    elif re.match(r"(CONSTRAINT|FOREIGN|CHECK)\b", corps, re.I) is None and corps:
        _lire_morceau(table, corps)


def schema_du_projet(projet: Projet) -> dict[str, Table]:
    textes = [f.texte for f in projet.fichiers if f.extension == ".sql"]
    for f in projet.fichiers:
        if f.est_code and DDL.search(f.texte):
            textes += [t for _, t in chaines(f) if DDL.search(t)]
    return lire_schema(textes)


# ---------------------------------------------------------------------------
# Plans d'exécution
# ---------------------------------------------------------------------------


def _q(nom: str) -> str:
    return '"' + nom.replace('"', "") + '"'


def base_en_memoire(tables: dict[str, Table]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for t in tables.values():
        if not t.colonnes:
            continue
        colonnes = ", ".join(_q(c) for c in t.colonnes)
        cle = f", PRIMARY KEY ({', '.join(_q(c) for c in t.cle)})" if t.cle and all(c in [x.lower() for x in t.colonnes] for c in t.cle) else ""
        try:
            con.execute(f"CREATE TABLE {_q(t.nom)} ({colonnes}{cle})")
        except sqlite3.Error:
            continue
        for i, groupe in enumerate(t.uniques + t.index):
            unique = "UNIQUE " if i < len(t.uniques) else ""
            try:
                con.execute(f"CREATE {unique}INDEX {_q(f'sendo_{t.nom}_{i}')} ON {_q(t.nom)} ({', '.join(_q(c) for c in groupe)})")
            except sqlite3.Error:
                pass
    return con


def plan(con: sqlite3.Connection, sql: str) -> Optional[list[str]]:
    try:
        return [ligne[-1] for ligne in con.execute("EXPLAIN QUERY PLAN " + sql)]
    except sqlite3.Error:
        return None


def parcours(details: list[str]) -> int:
    """Nombre de tables lues en entier (« SCAN t », hors sous-requête constante)."""
    return sum(1 for d in details if re.match(r"SCAN (?!CONSTANT ROW)", d))


def _plan_tolerant(con: sqlite3.Connection, tables: dict[str, Table], sql: str) -> Optional[list[str]]:
    """Plan de la requête ; une colonne ajoutée par le code (ALTER dynamique) est ajoutée à la volée."""
    for _ in range(6):
        try:
            return [ligne[-1] for ligne in con.execute("EXPLAIN QUERY PLAN " + sql)]
        except sqlite3.OperationalError as e:
            m = re.match(r"no such column: (?:\w+\.)?(\w+)", str(e))
            if not m:
                return None
            ajoutee = False
            for t in _tables_citees(sql, tables):
                try:
                    con.execute(f"ALTER TABLE {_q(t)} ADD COLUMN {_q(m.group(1))}")
                    tables[t].ajouter(m.group(1))
                    ajoutee = True
                    break
                except sqlite3.Error:
                    continue
            if not ajoutee:
                return None
        except sqlite3.Error:
            return None
    return None


def _tables_citees(sql: str, tables: dict[str, Table]) -> list[str]:
    noms = re.findall(r"\b(?:FROM|JOIN|UPDATE|INTO)\s+([\w.\"]+)", sql, re.I)
    return [n for n in (_nom(x) for x in noms) if n in tables]


def _conditions(sql: str) -> str:
    """Partie de la requête où les colonnes servent à filtrer ou à joindre."""
    morceaux = re.split(r"\b(WHERE|ON|USING)\b", sql, flags=re.I)
    return " ".join(morceaux[i + 1] for i in range(1, len(morceaux) - 1, 2) if i + 1 < len(morceaux))


def index_manquants(requetes_: list[Requete], tables: dict[str, Table]) -> list[IndexManquant]:
    """Index dont l'ajout supprime un parcours complet de table, preuve par le plan SQLite."""
    if not tables or not requetes_:
        return []
    con = base_en_memoire(tables)
    trouves: dict[tuple[str, str], IndexManquant] = {}
    for r in requetes_:
        details = _plan_tolerant(con, tables, r.texte)
        if not details or not parcours(details):
            continue
        conditions = _conditions(r.texte)
        candidats = [
            (nom, colonne) for nom in dict.fromkeys(_tables_citees(r.texte, tables)) for colonne in tables[nom].colonnes
            if colonne.lower() not in tables[nom].indexees() and colonne not in tables[nom].peu_de_valeurs
            and re.search(rf"\b{re.escape(colonne)}\b", conditions, re.I)
        ]
        # Une seule proposition par requête : les clés étrangères d'abord (jointures et filtres par parent).
        candidats.sort(key=lambda tc: (tc[1] not in tables[tc[0]].references and not tc[1].lower().endswith("_id")))
        for nom, colonne in candidats:
            if _index_aide(con, nom, colonne, r.texte, parcours(details)):
                trouves.setdefault((nom, colonne.lower()), IndexManquant(nom, colonne, [])).requetes.append(r)
                break
    con.close()
    return list(trouves.values())


def _index_aide(con: sqlite3.Connection, table: str, colonne: str, sql: str, avant: int) -> bool:
    try:
        con.execute(f"CREATE INDEX sendo_hypothese ON {_q(table)} ({_q(colonne)})")
    except sqlite3.Error:
        return False
    try:
        apres = plan(con, sql)
        return apres is not None and parcours(apres) < avant
    finally:
        con.execute("DROP INDEX sendo_hypothese")


def sqlite_embarque(projet: Projet) -> bool:
    return any(f.est_code and SQLITE_EMBARQUE.search(f.texte) for f in projet.fichiers)
