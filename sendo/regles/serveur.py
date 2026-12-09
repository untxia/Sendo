"""C. Scalable, le serveur : C04 (état en mémoire) et C08 (fichiers lourds), phase 3."""

from __future__ import annotations

import ast
import re
from typing import Iterable

from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle

from .. import code
from . import _exemples as _ex
from ._commun import cibles, est_serveur, pluriel, resumer, seuil


# ---------------------------------------------------------------------------
# C04 · État gardé en mémoire du serveur
# ---------------------------------------------------------------------------

NOM_ETAT = re.compile(
    r"(?i)(session|user|utilisateur|panier|cart|connexion|connection|socket|conversation|histor|chat|compteur|counter|quota|"
    r"rate|limit|tentative|attempt|token|jeton|verrou|lock|queue|job|tache|task|commande|order|vote|presence|online|store|"
    r"state|etat|memoire|memory|abonne|inscri)")
NOM_CACHE = re.compile(r"(?i)(cache|memo)")
CONTENEUR_JS = re.compile(r"^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(new\s+(?:Map|Set)\b|\{\s*\}|\[\s*\])", re.M)
CONTENEURS_PY = {"dict", "list", "set", "defaultdict", "OrderedDict", "Counter", "deque"}
MUTATIONS_PY = {"append", "add", "update", "setdefault", "pop", "extend", "clear", "appendleft", "remove", "insert", "popitem", "discard"}


def _etats_python(arbre: ast.Module) -> list[tuple[int, str]]:
    conteneurs: dict[str, int] = {}
    for n in arbre.body:
        cible, valeur = None, None
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            cible, valeur = n.targets[0].id, n.value
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            cible, valeur = n.target.id, n.value
        if cible and (isinstance(valeur, (ast.Dict, ast.List, ast.Set)) or (
                isinstance(valeur, ast.Call) and ast.unparse(valeur.func).split(".")[-1] in CONTENEURS_PY)):
            conteneurs[cible] = n.lineno
    mutes = set()
    for fonction in (n for n in ast.walk(arbre) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        for n in ast.walk(fonction):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in MUTATIONS_PY:
                racine = n.func.value
                while isinstance(racine, (ast.Call, ast.Attribute, ast.Subscript)):
                    racine = racine.func if isinstance(racine, ast.Call) else racine.value
                if isinstance(racine, ast.Name):
                    mutes.add(racine.id)
            elif isinstance(n, (ast.Assign, ast.AugAssign, ast.Delete)):
                for cible in (n.targets if isinstance(n, (ast.Assign, ast.Delete)) else [n.target]):
                    if isinstance(cible, ast.Subscript) and isinstance(cible.value, ast.Name):
                        mutes.add(cible.value.id)
    return [(ligne, nom) for nom, ligne in conteneurs.items() if nom in mutes]


def _etats_js(f: Fichier) -> list[tuple[int, str]]:
    propre = code.nettoyer_js(f.texte)
    profondeur, profondeurs = 0, []
    for c in propre:
        profondeurs.append(profondeur)
        profondeur += {"{": 1, "}": -1}.get(c, 0)
    resultat = []
    for m in CONTENEUR_JS.finditer(propre):
        if profondeurs[m.start()] != 0:
            continue
        nom = re.escape(m.group(1))
        mutation = re.compile(rf"\b{nom}\s*\.\s*(set|add|push|delete|clear|splice|unshift)\s*\(|\b{nom}\s*\[[^\]]+\]\s*(=(?!=)|\+=|-=)")
        if any(profondeurs[x.start()] > 0 for x in mutation.finditer(propre)):
            resultat.append((f.ligne_de(m.start()), m.group(1)))
    return resultat


def detecter_c04(projet: Projet) -> Iterable[Constat]:
    etats, caches = [], []
    for f in cibles(projet):
        if not est_serveur(f):
            continue
        trouves = _etats_python(f.ast) if f.est_python and isinstance(f.ast, ast.Module) else (_etats_js(f) if f.est_js else [])
        for ligne, nom in trouves:
            (caches if NOM_CACHE.search(nom) and not NOM_ETAT.search(nom) else etats).append((f.chemin, ligne, nom))
    yield from resumer(C04, etats, f"{pluriel(len(etats), 'état')} gardé{'s' if len(etats) > 1 else ''} dans la mémoire du serveur : "
                       "perdu au redémarrage, différent sur chaque instance")
    yield from resumer(C04, caches, f"{pluriel(len(caches), 'cache')} local au serveur : recalculé sur chaque instance",
                       gravite=Gravite.MOYENNE)


PANIER = '''"""API du panier."""

import psycopg
from fastapi import FastAPI

app = FastAPI()
{etat}

@app.post("/panier/{{client}}")
def ajouter(client: str, article: str) -> None:
    """Ajoute un article au panier du client."""
{corps}'''

C04 = Regle(
    id="C04", titre="État gardé en mémoire du serveur qui casse avec plusieurs instances ou en serverless", gravite=Gravite.ELEVEE,
    owasp=(), methode="R+IA",
    motif="dictionnaire, liste, Map ou Set déclaré au niveau du module d'un fichier serveur et modifié dans une fonction",
    conditions="fichiers serveur ; un nom de cache (cache, memo) donne une gravité moyenne : il est seulement recalculé par instance",
    correctif="le déplacer en base ou dans un cache partagé (Redis, KV)",
    exemple_vulnerable=_ex.projet({"api.py": PANIER.format(etat="paniers: dict[str, list[str]] = {}\n",
                                                           corps="    paniers.setdefault(client, []).append(article)\n")}),
    exemple_sain=_ex.projet({"api.py": PANIER.format(etat="", corps='    with psycopg.connect() as base:\n'
                                                     '        base.execute("INSERT INTO paniers (client, article) VALUES (%s, %s)", (client, article))\n')}),
    detecter=detecter_c04, portee="projet", phase=3,
)


# ---------------------------------------------------------------------------
# C08 · Fichiers lourds servis tels quels
# ---------------------------------------------------------------------------

DOSSIERS_SERVIS = {"public", "static", "assets", "media", "images", "img", "fonts", "medias"}
EXTENSIONS_LOURDES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".avif", ".svg", ".mp4", ".mov", ".webm",
                      ".avi", ".wav", ".mp3", ".flac", ".ttf", ".otf", ".woff", ".woff2", ".pdf", ".js", ".css", ".json"}
CONSEIL = {".png": "WebP ou AVIF", ".jpg": "WebP ou AVIF", ".jpeg": "WebP ou AVIF", ".gif": "vidéo MP4 ou WebM", ".bmp": "WebP",
           ".tif": "WebP", ".tiff": "WebP", ".wav": "MP3 ou Opus", ".flac": "MP3 ou Opus", ".ttf": "WOFF2", ".otf": "WOFF2",
           ".mov": "MP4 compressé", ".avi": "MP4 compressé"}


def detecter_c08(projet: Projet) -> Iterable[Constat]:
    limite = seuil("fichier_lourd_ko") * 1024
    elements = []
    for chemin in projet.tous_les_chemins:
        parties = chemin.lower().split("/")
        extension = "." + parties[-1].rsplit(".", 1)[-1] if "." in parties[-1] else ""
        if extension not in EXTENSIONS_LOURDES or not DOSSIERS_SERVIS.intersection(parties[:-1]):
            continue
        try:
            taille = (projet.racine / chemin).stat().st_size
        except OSError:
            continue
        if taille > limite:
            conseil = CONSEIL.get(extension, "compresser")
            elements.append((chemin, 1, f"{taille / 1024:.0f} Ko, {conseil}"))
    yield from resumer(C08, elements, f"{pluriel(len(elements), 'fichier lourd')} servi{'s' if len(elements) > 1 else ''} tel quel "
                       f"(plus de {seuil('fichier_lourd_ko'):.0f} Ko ; voir aussi Berde)", confiance=Confiance.SURE)


C08 = Regle(
    id="C08", titre="Fichiers lourds servis sans compression ni CDN (en lien avec Berde)", gravite=Gravite.FAIBLE, owasp=(), methode="R",
    motif="image, vidéo, son, police ou script de plus de fichier_lourd_ko (500 Ko par défaut) dans public/, static/, assets/…",
    conditions="dossiers servis au navigateur ; seuil réglable dans .sendo.json (seuils.fichier_lourd_ko)",
    correctif="compresser (WebP, AVIF, WOFF2, MP4) et servir par un CDN",
    exemple_vulnerable=_ex.projet({"static/photo.png": "x" * 3000,
                                   ".sendo.json": '{"parties_critiques": ["calcul.py"], "seuils": {"fichier_lourd_ko": 2}}\n'}),
    exemple_sain=_ex.projet({"static/photo.webp": "x" * 800,
                             ".sendo.json": '{"parties_critiques": ["calcul.py"], "seuils": {"fichier_lourd_ko": 2}}\n'}),
    detecter=detecter_c08, portee="projet", phase=3,
)


ACTIVES = [C04, C08]
