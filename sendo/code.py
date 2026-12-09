"""Analyse du code sans outil externe : fonctions, complexité, imports (imports : imports.py, doublons : doublons.py).

Python est lu avec ``ast`` (résultats sûrs). JavaScript et TypeScript sont lus après avoir vidé
commentaires et chaînes de caractères (résultats « à vérifier » : approximation sans analyseur complet).
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from dataclasses import dataclass

EXTENSIONS_JS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts", ".svelte", ".vue")


@dataclass
class Fonction:
    nom: str
    chemin: str
    ligne: int
    fin: int
    complexite: int

    @property
    def longueur(self) -> int:
        return self.fin - self.ligne + 1


# ---------------------------------------------------------------------------
# JavaScript : texte nettoyé (commentaires et chaînes vidés, lignes conservées)
# ---------------------------------------------------------------------------


def nettoyer_js(texte: str) -> str:
    """Remplace commentaires et contenus de chaînes par des espaces ; garde guillemets et sauts de ligne.

    Les expressions ``${...}`` des gabarits sont conservées (elles contiennent du code).
    """
    sortie: list[str] = []
    i, n = 0, len(texte)
    pile_gabarits: list[int] = []  # profondeur d'accolades à laquelle reprend chaque gabarit
    profondeur = 0
    precedent = ""  # dernier caractère significatif, pour distinguer division et expression régulière

    def vide(morceau: str) -> str:
        return "".join("\n" if c == "\n" else " " for c in morceau)

    def lire_gabarit(debut: int) -> int:
        """Lit un gabarit depuis ``debut`` (après le ` ou la } de reprise) jusqu'à ` ou ${."""
        j = debut
        while j < n:
            if texte[j] == "\\":
                j += 2
                continue
            if texte[j] == "`":
                sortie.append(vide(texte[debut:j]) + "`")
                return j + 1
            if texte.startswith("${", j):
                sortie.append(vide(texte[debut:j]) + "${")
                pile_gabarits.append(profondeur + 1)
                return -(j + 2)
            j += 1
        sortie.append(vide(texte[debut:]))
        return n

    while i < n:
        c = texte[i]
        if texte.startswith(("//", "/*"), i):
            fin = _fin_commentaire(texte, i)
            sortie.append(vide(texte[i:fin]))
            i = fin
        elif c in "\"'":
            j = _fin_chaine(texte, i)
            ferme = j < n and texte[j] == c
            sortie.append(c + vide(texte[i + 1:j]) + (c if ferme else ""))
            i = j + 1 if ferme else j
            precedent = c
        elif c == "`":
            sortie.append("`")
            r = lire_gabarit(i + 1)
            if r < 0:
                profondeur += 1
                i = -r
            else:
                i = r
            precedent = "`"
        elif c == "/" and _debut_regex(texte, i, precedent):
            # Expression régulière littérale : on la vide aussi.
            j = _fin_regex(texte, i)
            sortie.append("/" + vide(texte[i + 1:j]) + "/")
            i = j + 1
            precedent = "/"
        else:
            if c == "{":
                profondeur += 1
            elif c == "}":
                if pile_gabarits and pile_gabarits[-1] == profondeur:
                    pile_gabarits.pop()
                    profondeur -= 1
                    sortie.append("}")
                    r = lire_gabarit(i + 1)
                    if r < 0:
                        profondeur += 1
                        i = -r
                    else:
                        i = r
                    precedent = "`"
                    continue
                profondeur -= 1
            sortie.append(c)
            if not c.isspace():
                precedent = c
            i += 1
    return "".join(sortie)


def sans_chaines_py(texte: str) -> str:
    """Code Python sans chaînes ni commentaires (pour chercher un appel sans le confondre avec un exemple cité)."""
    morceaux = []
    try:
        for jeton in tokenize.generate_tokens(io.StringIO(texte).readline):
            if jeton.type in (tokenize.STRING, tokenize.COMMENT) or jeton.type == getattr(tokenize, "FSTRING_MIDDLE", -1):
                morceaux.append('""' if jeton.type == tokenize.STRING else "")
            else:
                morceaux.append(jeton.string)
            morceaux.append(" ")
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return texte
    return "".join(morceaux)


def _fin_commentaire(texte: str, i: int) -> int:
    if texte.startswith("//", i):
        fin = texte.find("\n", i)
        return len(texte) if fin < 0 else fin
    fin = texte.find("*/", i + 2)
    return len(texte) if fin < 0 else fin + 2


def _fin_chaine(texte: str, i: int) -> int:
    """Position du guillemet fermant (ou de la fin de ligne) d'une chaîne ouverte en ``i``."""
    j, guillemet = i + 1, texte[i]
    while j < len(texte) and texte[j] != guillemet and texte[j] != "\n":
        j += 2 if texte[j] == "\\" else 1
    return j


def _fin_regex(texte: str, i: int) -> int:
    """Position du « / » qui ferme l'expression régulière ouverte en ``i`` (les classes [...] peuvent contenir « / »)."""
    j, classe = i + 1, False
    while j < len(texte) and texte[j] != "\n":
        if texte[j] == "\\":
            j += 2
            continue
        if texte[j] == "[":
            classe = True
        elif texte[j] == "]":
            classe = False
        elif texte[j] == "/" and not classe:
            break
        j += 1
    return j


MOTS_AVANT_REGEX = {"return", "typeof", "case", "do", "else", "in", "of", "void", "yield", "await", "delete", "throw", "new"}


def _debut_regex(texte: str, i: int, precedent: str) -> bool:
    """Un « / » ouvre une expression régulière après un opérateur ou un mot comme « return »."""
    if texte.startswith(("//", "/*"), i):
        return False
    if not precedent or precedent in "(,=:[!&|?{};+-*%<>~^":
        return True
    j = i - 1
    while j >= 0 and texte[j] in " \t":
        j -= 1
    k = j
    while k >= 0 and (texte[k].isalnum() or texte[k] in "_$"):
        k -= 1
    return texte[k + 1:j + 1] in MOTS_AVANT_REGEX


DEBUT_FONCTION_JS = re.compile(
    r"""(?:
        \bfunction\s*\*?\s*(?P<nom1>[A-Za-z_$][\w$]*)?\s*\([^)]*\)[^{;]*\{                              # function nom(...) {
      | (?P<nom2>[A-Za-z_$][\w$]*)\s*[:=]\s*(?:async\s+)?(?:\([^()]*(?:\([^()]*\)[^()]*)*\)|[A-Za-z_$][\w$]*)\s*(?::\s*[^=;{]+)?=>\s*\{   # nom = (...) => {
      | ^[ \t]*(?:(?:public|private|protected|static|async|get|set|override)\s+)*(?P<nom3>(?!if\b|for\b|while\b|switch\b|catch\b|function\b|return\b)[A-Za-z_$][\w$]*)\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*(?::\s*[^{;]+)?\{   # méthode(...) {
    )""",
    re.VERBOSE | re.MULTILINE,
)
DECISIONS_JS = re.compile(r"\b(?:if|for|while|case|catch)\b|&&|\|\||\?\?|\?(?![.?:])")


def fermeture(propre: str, ouverture: int) -> int:
    """Position de l'accolade qui ferme celle ouverte en ``ouverture`` (texte nettoyé)."""
    profondeur = 0
    for i in range(ouverture, len(propre)):
        if propre[i] == "{":
            profondeur += 1
        elif propre[i] == "}":
            profondeur -= 1
            if profondeur == 0:
                return i
    return len(propre) - 1


def fonctions_js(chemin: str, texte: str) -> list[Fonction]:
    propre = nettoyer_js(texte)
    resultat: list[Fonction] = []
    bornes: list[tuple[int, int]] = []
    for m in DEBUT_FONCTION_JS.finditer(propre):
        nom = m.group("nom1") or m.group("nom2") or m.group("nom3") or "(anonyme)"
        ouverture = m.end() - 1
        fin = fermeture(propre, ouverture)
        corps = propre[ouverture:fin + 1]
        ligne = propre.count("\n", 0, m.start()) + 1 + (1 if propre[m.start()] == "\n" else 0)
        derniere = propre.count("\n", 0, fin) + 1
        resultat.append(Fonction(nom, chemin, ligne, derniere, 1 + len(DECISIONS_JS.findall(corps))))
        bornes.append((ouverture, fin))
    # Les décisions d'une fonction imbriquée ne comptent que pour elle (comme ESLint) ; sa longueur compte
    # aussi dans celle de la parente.
    propres = [fn.complexite for fn in resultat]
    for i, (debut, fin) in enumerate(bornes):
        enfants = [j for j, (d, f) in enumerate(bornes) if j != i and debut < d and f <= fin]
        directs = [j for j in enfants if not any(k != j and bornes[k][0] < bornes[j][0] and bornes[j][1] <= bornes[k][1] for k in enfants)]
        propres[i] -= sum(resultat[j].complexite - 1 for j in directs)
    for fn, c in zip(resultat, propres):
        fn.complexite = c
    return resultat


# ---------------------------------------------------------------------------
# Python : fonctions et complexité cyclomatique (même principe que mccabe, règle C901 de ruff)
# ---------------------------------------------------------------------------


def complexite_python(fonction: ast.AST) -> int:
    """1 + if/elif, boucles, except et cas de match, comme mccabe (règle C901 de ruff).

    Comme ruff, une fonction imbriquée ajoute sa propre complexité à celle de sa parente.
    """
    total = 1
    pile = list(ast.iter_child_nodes(fonction))
    while pile:
        n = pile.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            total += complexite_python(n)
            continue
        if isinstance(n, (ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.match_case)):
            total += 1
        pile.extend(ast.iter_child_nodes(n))
    return total


def fonctions_python(chemin: str, texte: str) -> list[Fonction]:
    try:
        arbre = ast.parse(texte)
    except (SyntaxError, ValueError):
        return []
    resultat = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef)):
            debut = noeud.decorator_list[0].lineno if noeud.decorator_list else noeud.lineno
            resultat.append(Fonction(noeud.name, chemin, debut, noeud.end_lineno or noeud.lineno, complexite_python(noeud)))
    return resultat


def fonctions(chemin: str, texte: str) -> list[Fonction]:
    if chemin.endswith(".py"):
        return fonctions_python(chemin, texte)
    if chemin.endswith(EXTENSIONS_JS):
        return fonctions_js(chemin, texte)
    return []


# ---------------------------------------------------------------------------
# JavaScript : corps des boucles
# ---------------------------------------------------------------------------

BOUCLE_JS = re.compile(r"\b(for|while)\s*\(|\.(forEach|map|flatMap|filter|reduce|some|every|find)\s*\(")


def _entre_parentheses(propre: str, ouvrante: int) -> str:
    """Contenu de la parenthèse ouverte à ``ouvrante``, parenthèse fermante comprise."""
    profondeur = 0
    for j in range(ouvrante, min(len(propre), ouvrante + 20000)):
        profondeur += {"(": 1, ")": -1}.get(propre[j], 0)
        if profondeur == 0:
            return propre[ouvrante + 1:j + 1]
    return propre[ouvrante + 1:]


def _fin_bloc(propre: str, debut: int) -> int:
    """Fin du bloc ou de l'instruction qui commence à ``debut``."""
    i = debut
    while i < len(propre) and propre[i].isspace():
        i += 1
    if i < len(propre) and propre[i] == "{":
        profondeur = 0
        for j in range(i, len(propre)):
            profondeur += {"{": 1, "}": -1}.get(propre[j], 0)
            if profondeur == 0:
                return j
        return len(propre)
    fin = re.compile(r";|\n").search(propre, i)
    return fin.end() if fin else len(propre)


def boucles_js(propre: str) -> list[tuple[int, int, str]]:
    """(début, fin, en-tête) du corps de chaque boucle du texte nettoyé : for, while, map, forEach…"""
    corps = []
    for m in BOUCLE_JS.finditer(propre):
        parentheses = _entre_parentheses(propre, m.end() - 1)
        apres = m.end() + len(parentheses)
        if m.group(1):
            corps.append((apres, _fin_bloc(propre, apres), m.group(0) + parentheses))
        else:
            corps.append((m.end(), apres, m.group(0)))
    return corps


def chaines_js(texte: str) -> list[tuple[int, str]]:
    """(ligne, texte) de chaque chaîne JavaScript ; les morceaux ``${...}`` deviennent « ? »."""
    propre = nettoyer_js(texte)
    resultat = []
    i, n = 0, len(propre)
    while i < n:
        c = propre[i]
        if c in "'\"":
            j = propre.find(c, i + 1)
            if j < 0:
                break
            resultat.append((texte.count("\n", 0, i) + 1, texte[i + 1:j]))
            i = j + 1
        elif c == "`":
            morceaux, j = [], i + 1
            while j < n and propre[j] != "`":
                if propre.startswith("${", j):
                    profondeur, j = 1, j + 2
                    while j < n and profondeur:
                        profondeur += {"{": 1, "}": -1}.get(propre[j], 0)
                        j += 1
                    morceaux.append("?")
                else:
                    morceaux.append(texte[j])
                    j += 1
            resultat.append((texte.count("\n", 0, i) + 1, "".join(morceaux)))
            i = j + 1
        else:
            i += 1
    return resultat
