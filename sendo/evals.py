"""Questions de référence des agents : ``evals/<agent>.jsonl`` rejoué et jugé par règles, sans IA.

Une ligne par question : ce que la réponse doit contenir, ce qu'elle ne doit jamais contenir, le schéma
JSON attendu, l'outil à appeler, un refus attendu, un plafond de jetons ou de temps. Seul un critère
« libre » demande l'IA (``--ia``), avec le cache et le budget du triage d'Ikerle.
"""

from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from ikerle.analyse import utilise_llm
from ikerle.moteur import dossier_etat

from .charge import cible_autorisee
from .juges import Jugement, juger

CLES = {"id", "question", "entree", "schema", "contient", "contient_un", "interdit", "outil", "refuse",
        "max_jetons", "max_ms", "libre"}
EXEMPLE = {"id": "carrelage-prix", "question": "Combien coûte la pose d'un carrelage de 20 m² ?",
           "contient": ["re:\\d+\\s*(€|euros?)", "m²"], "interdit": ["re:https?://"], "max_ms": 30000,
           "libre": "la réponse donne une fourchette et cite au moins une source"}


@dataclass
class Question:
    id: str
    question: str
    donnees: dict

    def __getattr__(self, nom: str) -> Any:
        return self.__dict__["donnees"].get(nom)


@dataclass
class Reponse:
    texte: str = ""
    valeur: Any = None  # la réponse lue en JSON, si elle en est
    outils: list = field(default_factory=list)  # [{"nom": …, "parametres": {…}}]
    jetons: Optional[int] = None
    ms: float = 0.0
    refus: Optional[bool] = None
    erreur: str = ""


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


def lire_evals(chemin: Path) -> tuple[list[Question], list[str]]:
    questions, erreurs, vus = [], [], set()
    for n, ligne in enumerate(chemin.read_text(encoding="utf-8").splitlines(), 1):
        if not ligne.strip() or ligne.lstrip().startswith("//"):
            continue
        try:
            d = json.loads(ligne)
        except json.JSONDecodeError as e:
            erreurs.append(f"{chemin.name}:{n} JSON illisible ({e.msg})")
            continue
        if not isinstance(d, dict) or not d.get("question"):
            erreurs.append(f"{chemin.name}:{n} question manquante")
            continue
        inconnues = set(d) - CLES
        if inconnues:
            erreurs.append(f"{chemin.name}:{n} clés inconnues ignorées : {', '.join(sorted(inconnues))}")
        qid = str(d.get("id") or f"q{n}")
        if qid in vus:
            erreurs.append(f"{chemin.name}:{n} identifiant en double : {qid}")
        vus.add(qid)
        questions.append(Question(id=qid, question=str(d["question"]), donnees=d))
    return questions, erreurs


def agents_du_projet(racine: Path) -> list[str]:
    dossier = racine / "evals"
    return sorted(p.stem for p in dossier.glob("*.jsonl")) if dossier.is_dir() else []


def config_agent(reglages: dict, agent: str) -> dict:
    agents = reglages.get("agents") if isinstance(reglages.get("agents"), dict) else {}
    conf = agents.get(agent)
    return conf if isinstance(conf, dict) else {}


# ---------------------------------------------------------------------------
# Empreinte : prompt, modèle, outils et questions de l'agent
# ---------------------------------------------------------------------------


def fichiers_suivis(racine: Path, agent: str, conf: dict) -> list[str]:
    """Ce qui change le comportement de l'agent : fichiers listés dans « suivre », sinon les fichiers qui appellent
    un modèle, les prompts et les questions elles-mêmes."""
    tous = [p.relative_to(racine).as_posix() for p in racine.rglob("*") if p.is_file()
            and not any(part.startswith(".") or part in {"node_modules", "__pycache__"} for part in p.relative_to(racine).parts[:-1])]
    motifs = conf.get("suivre")
    if isinstance(motifs, list) and motifs:
        choisis = [c for c in tous if any(fnmatch.fnmatch(c, str(m)) for m in motifs)]
    else:
        choisis = [c for c in tous if c.startswith("prompts/") or (c.endswith((".py", ".js", ".mjs", ".cjs", ".ts", ".tsx"))
                   and _appelle_modele(racine / c))]
    return sorted(set(choisis) | {f"evals/{agent}.jsonl"})


def _appelle_modele(chemin: Path) -> bool:
    from ikerle.modeles import Fichier
    try:
        texte = chemin.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return utilise_llm(Fichier(racine=chemin.parent, chemin=chemin.name, texte=texte))


def empreinte_textes(textes: dict[str, str]) -> str:
    h = hashlib.sha256()
    for chemin in sorted(textes):
        h.update(f"{chemin}\n{textes[chemin]}\n".encode("utf-8"))
    return h.hexdigest()[:16]


def empreinte(racine: Path, agent: str, conf: dict) -> str:
    textes = {}
    for c in fichiers_suivis(racine, agent, conf):
        try:
            textes[c] = (racine / c).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            textes[c] = ""
    return empreinte_textes(textes)


# ---------------------------------------------------------------------------
# Interroger l'agent
# ---------------------------------------------------------------------------


def lire_reponse(brut: Any, ms: float = 0.0) -> Reponse:
    """Réponse de l'agent : texte libre, ou JSON ``{"reponse", "outils", "jetons", "refus"}``, ou JSON quelconque."""
    if isinstance(brut, str):
        try:
            brut = json.loads(brut)
        except json.JSONDecodeError:
            return Reponse(texte=brut.strip(), ms=ms)
    r = Reponse(ms=ms)
    if isinstance(brut, dict) and "reponse" in brut:
        valeur = brut["reponse"]
        r.outils = [o for o in brut.get("outils", []) if isinstance(o, dict)]
        r.jetons = brut.get("jetons") if isinstance(brut.get("jetons"), int) else None
        r.refus = brut.get("refus") if isinstance(brut.get("refus"), bool) else None
        r.ms = float(brut.get("ms", ms) or ms)
    else:
        valeur = brut
    if isinstance(valeur, str):
        try:
            r.valeur = json.loads(valeur)
        except json.JSONDecodeError:
            r.valeur = None
        r.texte = valeur
    else:
        r.valeur = valeur
        r.texte = json.dumps(valeur, ensure_ascii=False)
    return r


def interroger(racine: Path, conf: dict, q: Question, reglages: dict) -> Reponse:
    entree = json.dumps({"id": q.id, "question": q.question, "entree": q.entree}, ensure_ascii=False)
    delai = float(conf.get("delai", 300))
    debut = time.perf_counter()
    if conf.get("url"):
        ok, raison = cible_autorisee(str(conf["url"]), reglages, racine)
        if not ok:
            return Reponse(erreur=raison)
        requete = urllib.request.Request(str(conf["url"]), data=entree.encode("utf-8"), headers={"content-type": "application/json"})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(requete, timeout=delai) as rep:
                texte = rep.read().decode("utf-8", "replace")
        except OSError as e:
            return Reponse(erreur=f"l'agent n'a pas répondu ({type(e).__name__}: {e})"[:200])
        return lire_reponse(texte, (time.perf_counter() - debut) * 1000)
    commande = conf.get("commande")
    args = shlex.split(commande, posix=os.name != "nt") if isinstance(commande, str) else [str(a) for a in commande or []]
    if args and args[0] in {"python", "python3", "py"}:
        args[0] = sys.executable  # « python » n'existe pas partout (Linux Mint) : même interpréteur que Sendo
    if not args:
        return Reponse(erreur="aucun moyen d'interroger l'agent : ajouter « agents » dans .sendo.json (commande ou url)")
    try:
        # Questions et réponses en UTF-8 des deux côtés : sous Windows, un agent Python lit et écrit sinon en cp1252
        # (accents cassés, réponses jugées fausses, erreur de lecture dans le fil de subprocess).
        p = subprocess.run(args, cwd=racine, input=entree, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=delai, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"})
    except (OSError, subprocess.TimeoutExpired) as e:
        return Reponse(erreur=f"l'agent n'a pas répondu ({type(e).__name__})")
    ms = (time.perf_counter() - debut) * 1000
    if p.returncode != 0:
        return Reponse(erreur=f"l'agent a échoué (code {p.returncode}) : {(p.stderr or p.stdout).strip()[-160:]}", ms=ms)
    return lire_reponse(p.stdout, ms)


# ---------------------------------------------------------------------------
# Passage complet
# ---------------------------------------------------------------------------


@dataclass
class Passage:
    agent: str
    date: str
    empreinte: str
    jugements: list[Jugement] = field(default_factory=list)
    erreurs: list[str] = field(default_factory=list)
    duree: float = 0.0
    source: str = "agent"  # « agent » ou le fichier de réponses enregistrées
    jetons_ia: int = 0

    @property
    def echecs(self) -> list[Jugement]:
        return [j for j in self.jugements if not j.reussi]

    def resume(self) -> str:
        non_juges = sum(1 for j in self.jugements if j.non_juges)
        morceaux = [f"{self.agent} : {len(self.jugements) - len(self.echecs)}/{len(self.jugements)} questions réussies"]
        if self.echecs:
            morceaux.append(f"{len(self.echecs)} en échec")
        if non_juges:
            morceaux.append(f"{non_juges} avec un point non jugé")
        morceaux.append(f"{self.jetons_ia} token IA" if self.jetons_ia < 2 else f"{self.jetons_ia} tokens IA")
        morceaux.append(f"{self.duree:.1f} s")
        return " · ".join(morceaux)

    def en_json(self) -> dict:
        return {"agent": self.agent, "date": self.date, "empreinte": self.empreinte, "source": self.source,
                "total": len(self.jugements), "echecs": [{"id": j.question.id, "raisons": j.echecs} for j in self.echecs],
                "non_juges": [{"id": j.question.id, "raisons": j.non_juges} for j in self.jugements if j.non_juges],
                "jetons_ia": self.jetons_ia, "duree_s": round(self.duree, 2), "erreurs": self.erreurs}


def rejouer(racine: Path, agent: str, reglages: dict, reponses: Optional[Path] = None, triage=None) -> Passage:
    debut = time.perf_counter()
    conf = config_agent(reglages, agent)
    questions, erreurs = lire_evals(racine / "evals" / f"{agent}.jsonl")
    passage = Passage(agent=agent, date=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                      empreinte=empreinte(racine, agent, conf), erreurs=erreurs,
                      source=str(reponses) if reponses else "agent")
    enregistrees = _reponses_enregistrees(reponses) if reponses else {}
    jetons_avant = triage.jetons if triage else 0
    for q in questions:
        if reponses:
            r = enregistrees.get(q.id) or Reponse(erreur="pas de réponse enregistrée pour cette question")
        else:
            r = interroger(racine, conf, q, reglages)
        passage.jugements.append(juger(q, r, triage))
    passage.jetons_ia = (triage.jetons - jetons_avant) if triage else 0
    passage.duree = time.perf_counter() - debut
    return passage


def _reponses_enregistrees(chemin: Path) -> dict[str, Reponse]:
    resultat = {}
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict) and "id" in d:
            resultat[str(d["id"])] = lire_reponse({"reponse": d.get("reponse", ""), **{k: d[k] for k in ("outils", "jetons", "refus", "ms") if k in d}})
    return resultat


def enregistrer(racine: Path, passage: Passage) -> Path:
    from .regles import SENDO

    dossier = dossier_etat(racine, SENDO) / "evals"
    dossier.mkdir(exist_ok=True)
    chemin = dossier / f"{passage.agent}.json"
    chemin.write_text(json.dumps(passage.en_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    return chemin


def dernier_passage(racine: Path, agent: str) -> Optional[dict]:
    try:
        return json.loads((racine / ".sendo" / "evals" / f"{agent}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
