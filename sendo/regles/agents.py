"""C. Scalable, les appels aux modèles : C05, C06 et C07 (phase 3). Coût par requête : cout_ia.py."""

from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath
from typing import Iterable

from ikerle.analyse import APPEL_LLM
from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle

from .. import code, couts, imports
from . import _exemples as _ex
from ._commun import cibles, est_serveur, pluriel, resumer

STREAMING = re.compile(r"\bstream['\"]?\s*[:=]\s*(true|True)\b|\.stream\s*\(|StreamingResponse|EventSourceResponse|text/event-stream"
                       r"|ReadableStream|to(Data|Text|UIMessage)StreamResponse|\bstream(Text|Object)\s*\(")
FILE_ATTENTE = re.compile(r"BackgroundTasks|add_task\s*\(|\.delay\s*\(|apply_async\s*\(|\b(celery|dramatiq|bullmq|inngest|qstash)\b"
                          r"|\bQueue\s*\(|enqueue|waitUntil\s*\(|\bafter\s*\(|trigger\.dev|\bnew\s+Worker\s*\(")
ENVOI_EMAIL = re.compile(r"\bsendMail\s*\(|\.emails\.send\s*\(|\bsend_mail\s*\(|\bsmtplib\.|\bsgMail\.send\s*\(|\bsend_?[eE]mail\s*\(")


def fonctions_qui_appellent(f: Fichier) -> set[str]:
    """Noms des fonctions du fichier qui contiennent un appel au modèle."""
    lignes = couts.appels_modele(f)
    if not lignes:
        return set()
    return {fn.nom for fn in code.fonctions(f.chemin, f.texte) if any(fn.ligne <= x <= fn.fin for x in lignes)}


def _imports_nommes(f: Fichier, par_chemin: dict[str, Fichier]) -> dict[str, Fichier]:
    """Nom importé → fichier local qui le définit."""
    noms: dict[str, Fichier] = {}
    if f.est_js:
        for m in re.finditer(r"import\s*\{([^}]*)\}\s*from\s*['\"](\.[^'\"]+)['\"]", f.texte):
            cible = imports.resoudre_js(f.chemin, m.group(2), set(par_chemin))
            if cible:
                for nom in m.group(1).split(","):
                    nom = nom.split(" as ")[-1].strip()
                    if nom:
                        noms[nom] = par_chemin[cible]
    elif f.est_python and f.ast is not None:
        modules = {imports.module_python(c): c for c in par_chemin if c.endswith(".py")}
        paquet = PurePosixPath(f.chemin).parent.parts
        for n in ast.walk(f.ast):
            if isinstance(n, ast.ImportFrom) and n.module:
                base = list(paquet[:len(paquet) - (n.level - 1)]) if n.level else []
                cible = modules.get(".".join([*base, n.module]))
                if cible:
                    for alias in n.names:
                        noms[alias.asname or alias.name] = par_chemin[cible]
    return noms


# ---------------------------------------------------------------------------
# C05 · Tâche longue exécutée pendant la requête
# ---------------------------------------------------------------------------


def taches_longues(f: Fichier, par_chemin: dict[str, Fichier]) -> list[tuple[int, str]]:
    if STREAMING.search(f.texte) or FILE_ATTENTE.search(f.texte):
        return []
    trouvees = [(ligne, "appel au modèle") for ligne in couts.appels_modele(f)]
    trouvees += [(f.ligne_de(m.start()), "envoi d'e-mail") for m in ENVOI_EMAIL.finditer(f.texte)]
    for nom, g in _imports_nommes(f, par_chemin).items():
        if STREAMING.search(g.texte) or FILE_ATTENTE.search(g.texte):
            continue
        quoi = "appel au modèle" if nom in fonctions_qui_appellent(g) else ("envoi d'e-mail" if ENVOI_EMAIL.search(g.texte) and nom in {
            fn.nom for fn in code.fonctions(g.chemin, g.texte)} else "")
        if not quoi:
            continue
        propre = code.nettoyer_js(f.texte) if f.est_js else f.texte
        for m in re.finditer(rf"(?<![\w.$]){re.escape(nom)}\s*\(", propre):
            if not re.match(r"\s*(import|from)\b", f.lignes[f.ligne_de(m.start()) - 1]):
                trouvees.append((f.ligne_de(m.start()), f"{nom}() : {quoi} dans {g.chemin}"))
    return sorted(set(trouvees))


def detecter_c05(projet: Projet) -> Iterable[Constat]:
    par_chemin = {f.chemin: f for f in projet.fichiers if f.est_code}
    elements = [(f.chemin, ligne, quoi) for f in cibles(projet) if est_serveur(f) for ligne, quoi in taches_longues(f, par_chemin)]
    yield from resumer(C05, elements, f"{pluriel(len(elements), 'tâche longue')} faite{'s' if len(elements) > 1 else ''} pendant la "
                       "requête HTTP, sans file d'attente ni réponse en flux", confiance=Confiance.A_VERIFIER)


ROUTE_RESUME = '''"""Résumé d'un document."""

import os

import anthropic
from fastapi import {import_}

app = FastAPI()
client = anthropic.Anthropic()
{fonction}

@app.post("/resume")
def resume(texte: str{parametres}) -> dict[str, str]:
    """Résume le texte envoyé."""
{corps}'''
RESUMER = '''

def resumer(texte: str) -> str:
    """Résumé en cinq lignes."""
    rep = client.messages.create(model=os.environ["MODELE"], max_tokens=400, messages=[{"role": "user", "content": texte}])
    return rep.content[0].text

'''

C05 = Regle(
    id="C05", titre="Tâche longue (IA, e-mail, import) exécutée pendant la requête au lieu d'une file d'attente", gravite=Gravite.MOYENNE,
    owasp=(), methode="R+IA",
    motif="fichier serveur qui appelle un modèle ou envoie un e-mail, directement ou par une fonction importée d'un module local, "
          "sans réponse en flux (stream) ni file d'attente (BackgroundTasks, Celery, BullMQ, waitUntil…)",
    conditions="fichiers serveur (routes, createServer, FastAPI, Flask)",
    correctif="file d'attente, réponse immédiate puis traitement en arrière-plan ; ou réponse en flux",
    exemple_vulnerable=_ex.projet({"api.py": ROUTE_RESUME.format(import_="FastAPI", fonction=RESUMER, parametres="",
                                                                 corps='    return {"resume": resumer(texte)}\n')}),
    exemple_sain=_ex.projet({"api.py": ROUTE_RESUME.format(import_="BackgroundTasks, FastAPI", fonction=RESUMER, parametres=", taches: BackgroundTasks",
                                                           corps='    taches.add_task(resumer, texte)\n    return {"etat": "en cours"}\n')}),
    detecter=detecter_c05, portee="projet", phase=3,
)


# ---------------------------------------------------------------------------
# C06 · Historique envoyé en entier au modèle
# ---------------------------------------------------------------------------

BORNE_HISTORIQUE = re.compile(r"(?i)tronqu|trim|resum|summar|compact|fenetre|window|max_?messages|max_?historique|max_?history|"
                              r"context_management|derniers|last_n")


def _historiques_python(f: Fichier) -> list[tuple[int, str]]:
    arbre = f.ast
    if arbre is None:
        return []
    grandit, bornee = set(), set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
            if n.func.attr in {"append", "extend", "insert"}:
                grandit.add(n.func.value.id)
            elif n.func.attr == "pop" and n.args:
                bornee.add(n.func.value.id)
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
            grandit.add(n.target.id)
        elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, ast.Slice):
            bornee.add(n.value.id)
        elif isinstance(n, ast.Delete):
            bornee.update(t.value.id for t in n.targets if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name))
    trouves = []
    for ligne in couts.appels_modele(f):
        for n in ast.walk(arbre):
            if not (isinstance(n, ast.Call) and n.lineno == ligne):
                continue
            for k in n.keywords:
                if k.arg != "messages":
                    continue
                noms = [k.value.id] if isinstance(k.value, ast.Name) else [
                    x.value.id for x in ast.walk(k.value) if isinstance(x, ast.Starred) and isinstance(x.value, ast.Name)]
                if isinstance(k.value, ast.BinOp) and isinstance(k.value.left, ast.Name):
                    noms.append(k.value.left.id)
                trouves += [(ligne, nom) for nom in noms if nom in grandit and nom not in bornee]
    return trouves


def _historiques_js(f: Fichier) -> list[tuple[int, str]]:
    propre = code.nettoyer_js(f.texte)
    trouves = []
    for ligne in couts.appels_modele(f):
        appel = couts.texte_appel(f, ligne)
        for m in re.finditer(r"\bmessages\s*:\s*(?:\[\s*\.\.\.)?([A-Za-z_$][\w$]*)\b(?!\s*\.\s*(slice|filter)\s*\()", appel):
            nom = re.escape(m.group(1))
            vient_du_client = re.search(rf"\{{[^}}]*\b{nom}\b[^}}]*\}}\s*=\s*(await\s+\w+\.json\(\)|\w+\.body)|\b{nom}\s*=\s*\w+\.body\.{nom}", propre)
            grandit = re.search(rf"\b{nom}\s*\.\s*(push|unshift|concat)\s*\(", propre) or vient_du_client
            borne = re.search(rf"\b{nom}\s*\.\s*(slice|splice|shift)\s*\(|\b{nom}\s*=\s*{nom}\s*\.\s*slice", propre)
            if grandit and not borne:
                trouves.append((ligne, m.group(1)))
    return trouves


def detecter_c06(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in cibles(projet):
        if not couts.appels_modele(f) or BORNE_HISTORIQUE.search(f.texte):
            continue
        trouves = _historiques_python(f) if f.est_python else _historiques_js(f)
        elements += [(f.chemin, ligne, f"« {nom} » grossit à chaque échange") for ligne, nom in sorted(set(trouves))]
    yield from resumer(C06, elements, f"{pluriel(len(elements), 'historique')} envoyé{'s' if len(elements) > 1 else ''} en entier au modèle",
                       confiance=Confiance.A_VERIFIER)


CHAT = '''"""Conversation avec l'assistant."""

import os

import anthropic

client = anthropic.Anthropic()
historique: list[dict[str, str]] = []
{constante}

def repondre(question: str) -> str:
    """Réponse de l'assistant, avec le contexte de la conversation."""
    historique.append({{"role": "user", "content": question}})
    rep = client.messages.create(model=os.environ["MODELE"], max_tokens=500, messages={messages})
    historique.append({{"role": "assistant", "content": rep.content[0].text}})
    return rep.content[0].text


if __name__ == "__main__":
    print(repondre("Bonjour"))
'''

C06 = Regle(
    id="C06", titre="Historique de conversation envoyé en entier au modèle, sans limite", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="messages= ou messages: une liste qui grossit (append, push, += ou historique envoyé par le navigateur) "
          "sans découpage (slice, [-n:], shift), résumé ni compaction",
    conditions="fichiers qui appellent un modèle",
    correctif="garder les derniers échanges et résumer les anciens",
    exemple_vulnerable=_ex.projet({"chat.py": CHAT.format(constante="", messages="historique")}),
    exemple_sain=_ex.projet({"chat.py": CHAT.format(constante="DERNIERS_ECHANGES = 20\n", messages="historique[-DERNIERS_ECHANGES:]")}),
    detecter=detecter_c06, portee="projet", phase=3,
)


# ---------------------------------------------------------------------------
# C07 · Appels IA en série dans une boucle
# ---------------------------------------------------------------------------

PARALLELE_OU_CACHE = re.compile(r"Promise\.(all|allSettled)|asyncio\.gather|TaskGroup|ThreadPoolExecutor|as_completed|p-limit|pLimit|"
                                r"Semaphore|batches\.create|lru_cache|@cache\b|functools\.cache|\bmemo|\bcache\.(get|set)\(|\bredis\b", re.I)


def appels_en_serie(f: Fichier) -> list[tuple[int, str]]:
    locales = fonctions_qui_appellent(f)
    trouves = []
    if f.est_python and f.ast is not None:
        for boucle in ast.walk(f.ast):
            if not isinstance(boucle, (ast.For, ast.AsyncFor)):
                continue
            if isinstance(boucle.iter, ast.Call) and ast.unparse(boucle.iter.func) == "range":
                continue  # boucle d'étapes d'un agent : chaque appel dépend du précédent
            for n in (x for corps in boucle.body for x in ast.walk(corps)):
                if isinstance(n, ast.Call):
                    nom = ast.unparse(n.func)
                    if APPEL_LLM.search(nom + "(") or nom in locales:
                        trouves.append((n.lineno, nom))
    elif f.est_js:
        propre = code.nettoyer_js(f.texte)
        appels = re.compile(rf"(?<![\w$.])({'|'.join(map(re.escape, locales))})\s*\(" if locales else r"(?!x)x")
        for debut, fin, entete in code.boucles_js(propre):
            if entete.startswith("while") or (entete.startswith("for") and ";" in entete):
                continue
            morceau = propre[debut:fin]
            for m in [*APPEL_LLM.finditer(morceau), *appels.finditer(morceau)]:
                trouves.append((f.ligne_de(debut + m.start()), m.group(0).rstrip("( ")))
    return sorted(set(trouves))


def detecter_c07(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in cibles(projet):
        lignes = couts.appels_modele(f)
        if not lignes or PARALLELE_OU_CACHE.search(f.texte):
            continue
        if all(couts.fournisseur(couts.texte_appel(f, x), f.texte) == "Ollama" for x in lignes):
            continue  # un modèle local traite les requêtes une par une : paralléliser n'y gagne rien
        elements += [(f.chemin, ligne, nom) for ligne, nom in appels_en_serie(f)]
    yield from resumer(C07, elements, f"{pluriel(len(elements), 'appel')} au modèle fait{'s' if len(elements) > 1 else ''} un par un "
                       "dans une boucle", confiance=Confiance.A_VERIFIER)


TRADUCTION = '''"""Traduction des fiches produit."""

import asyncio
import os

import anthropic

client = anthropic.AsyncAnthropic()


async def traduire(texte: str) -> str:
    """Traduction en anglais."""
    rep = await client.messages.create(model=os.environ["MODELE"], max_tokens=800, messages=[{{"role": "user", "content": texte}}])
    return rep.content[0].text


async def traduire_tout(fiches: list[str]) -> list[str]:
    """Traduit toutes les fiches."""
{corps}

if __name__ == "__main__":
    print(asyncio.run(traduire_tout(["Chaise en chêne", "Table basse"])))
'''

C07 = Regle(
    id="C07", titre="Appels IA en série qui pourraient être faits en parallèle ou mis en cache", gravite=Gravite.FAIBLE, owasp=(),
    methode="R+IA",
    motif="appel au modèle (ou à une fonction du fichier qui l'appelle) dans une boucle sur une liste, sans Promise.all, "
          "asyncio.gather, Batches ni cache",
    conditions="fichiers qui appellent un modèle distant ; les boucles d'étapes d'un agent (range, while) et Ollama sont écartés",
    correctif="paralléliser (Promise.all, asyncio.gather, API Batches) ou mettre en cache",
    exemple_vulnerable=_ex.projet({"traduction.py": TRADUCTION.format(
        corps="    resultat = []\n    for fiche in fiches:\n        resultat.append(await traduire(fiche))\n    return resultat\n")}),
    exemple_sain=_ex.projet({"traduction.py": TRADUCTION.format(
        corps="    return list(await asyncio.gather(*(traduire(fiche) for fiche in fiches)))\n")}),
    detecter=detecter_c07, portee="projet", phase=3,
)


ACTIVES = [C05, C06, C07]
