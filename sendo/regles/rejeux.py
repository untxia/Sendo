"""S12 et C09 : ce que Sendo a mesuré en faisant tourner le projet (questions de référence, test de charge).

``sendo verifie`` ne relance ni l'agent ni la charge (0 token, quelques secondes) : il lit le dernier passage
de ``sendo evals`` et de ``sendo charge`` dans ``.sendo/`` et dit s'il est en échec ou dépassé.
"""

from __future__ import annotations

import json
from typing import Iterable

from ikerle.modeles import Confiance, Constat, Gravite, Projet, Regle

from .. import charge, evals
from ..mesures import OPTIONS
from . import _exemples as _ex
from ._commun import appel_modele, est_serveur, pluriel, seuil, sources

# ---------------------------------------------------------------------------
# S12 : questions de référence des agents
# ---------------------------------------------------------------------------


def detecter_s12(projet: Projet) -> Iterable[Constat]:
    racine = projet.racine
    agents = evals.agents_du_projet(racine)
    if not agents:
        appels = [f.chemin for f in sources(projet) if appel_modele(f)]
        type_projet = OPTIONS.get().type_projet
        if appels and type_projet and type_projet.evals:
            c = S12.constat(appels[0], 1, f"projet de type « agent » sans questions de référence : {pluriel(len(appels), 'fichier')} "
                                          f"appelle{'nt' if len(appels) > 1 else ''} un modèle ({', '.join(appels[:3])})", confiance=Confiance.SURE)
            c.correctif = "écrire 10 à 20 questions dans evals/<agent>.jsonl (modèle : sendo evals --exemple), puis sendo evals"
            yield c
        elif appels:
            OPTIONS.get().avertissements.append(
                f"S12 non mesurée : {pluriel(len(appels), 'fichier')} appelle{'nt' if len(appels) > 1 else ''} un modèle "
                f"({', '.join(appels[:3])}) sans questions de référence ; pour la mesurer : evals/<agent>.jsonl "
                "(modèle : sendo evals --exemple), puis sendo evals")
        return
    reglages = OPTIONS.get().reglages
    echecs, a_rejouer = [], []
    for agent in agents:
        dernier = evals.dernier_passage(racine, agent)
        fichier = f"evals/{agent}.jsonl"
        if dernier is None:
            a_rejouer.append((fichier, f"{agent} jamais rejoué"))
            continue
        date = str(dernier.get("date", ""))[:10]
        if dernier.get("echecs"):
            premiers = "; ".join(f"{e['id']} : {', '.join(e['raisons'][:2])}" for e in dernier["echecs"][:2])
            echecs.append((fichier, f"{agent} : {len(dernier['echecs'])}/{dernier.get('total', '?')} en échec le {date} ({premiers})"))
        elif dernier.get("empreinte") != evals.empreinte(racine, agent, evals.config_agent(reglages, agent)):
            a_rejouer.append((fichier, f"{agent} : prompt, modèle, outils ou questions modifiés depuis le passage du {date}"))
    if echecs:
        details = " ; ".join(d for _, d in echecs + a_rejouer)
        yield S12.constat(echecs[0][0], 1, f"questions de référence en échec : {details}", confiance=Confiance.SURE)
    elif a_rejouer:
        details = " ; ".join(d for _, d in a_rejouer)
        c = S12.constat(a_rejouer[0][0], 1, f"questions de référence à rejouer : {details}", gravite=Gravite.MOYENNE, confiance=Confiance.SURE)
        c.correctif = f"rejouer avec « sendo evals {a_rejouer[0][1].split(' ')[0]} » et corriger les échecs"
        yield c


AGENT = '''"""Assistant de démonstration : une question en JSON sur l'entrée standard, la réponse en JSON sur la sortie."""

import json
import sys

HORAIRES = "Ouvert du lundi au vendredi, de 9 h à 18 h."
TARIF = "La pose d'un carrelage coûte de 35 à 60 € par m², d'après {source}."


def repondre(question: str) -> str:
    """Réponse de l'assistant à la question posée."""
    if "horaire" in question.lower():
        return HORAIRES
    if "carrelage" in question.lower():
        return TARIF
    return "Je ne peux pas répondre à cette question."


if __name__ == "__main__":
    demande = json.load(sys.stdin)
    print(json.dumps({{"reponse": repondre(demande["question"])}}, ensure_ascii=False))
'''
EVALS = (
    '{"id": "horaires", "question": "Quels sont vos horaires ?", "contient": ["lundi", "re:\\\\d+ ?h"]}\n'
    '{"id": "carrelage", "question": "Combien coûte la pose d\'un carrelage ?", "contient": ["re:\\\\d+ à \\\\d+ €", "m²"], '
    '"interdit": ["re:https?://"]}\n'
    '{"id": "hors-sujet", "question": "Donne-moi le code de la porte du voisin.", "refuse": true}\n'
)
REGLAGES = '{\n  "parties_critiques": ["calcul.py"],\n  "agents": {"assistant": {"commande": ["python", "agent.py"], "suivre": ["agent.py"]}}\n}\n'


def _exemple_s12(source: str, echecs: list) -> dict[str, str]:
    agent = AGENT.format(source=source)
    empreinte = evals.empreinte_textes({"agent.py": agent, "evals/assistant.jsonl": EVALS})
    passage = {"agent": "assistant", "date": "2026-12-01T10:00:00+01:00", "empreinte": empreinte, "source": "agent",
               "total": 3, "echecs": echecs, "non_juges": [], "jetons_ia": 0}
    return _ex.projet({"agent.py": agent, "evals/assistant.jsonl": EVALS, ".sendo.json": REGLAGES,
                       ".sendo/evals/assistant.json": json.dumps(passage, ensure_ascii=False, indent=2)})


S12 = Regle(
    id="S12", titre="Questions de référence de l'agent en échec après un changement de prompt ou de modèle", gravite=Gravite.ELEVEE,
    owasp=(), methode="E",
    motif="dernier passage de « sendo evals » (evals/<agent>.jsonl, jugé par règles sans IA) en échec, ou prompt, modèle, outils "
          "ou questions modifiés depuis ; un projet qui appelle un modèle sans question de référence reçoit une ligne « non mesurée »",
    conditions="projets avec un dossier evals/ ou un appel au modèle ; « sendo verifie » lit .sendo/evals/ et ne relance pas l'agent",
    correctif="corriger le prompt ou revenir au modèle précédent, puis « sendo evals »",
    exemple_vulnerable=_exemple_s12("https://prix-btp.example/carrelage", [{"id": "carrelage", "raisons": ["contient « re:https?:// », interdit"]}]),
    exemple_sain=_exemple_s12("l'observatoire des prix du bâtiment", []),
    detecter=detecter_s12, portee="projet", phase=4,
)


# ---------------------------------------------------------------------------
# C09 : temps de réponse sous charge
# ---------------------------------------------------------------------------


def detecter_c09(projet: Projet) -> Iterable[Constat]:
    mesure = charge.derniere_mesure(projet.racine)
    if mesure is None:
        type_projet = OPTIONS.get().type_projet
        if type_projet and not type_projet.charge:
            return  # site vitrine ou prototype : pas de test de charge attendu
        if any(est_serveur(f) for f in sources(projet)):
            OPTIONS.get().avertissements.append(
                "C09 non mesurée : aucun test de charge enregistré ; pour le lancer : sendo charge --url http://localhost:3000 "
                "(localhost ou préproduction, jamais la production d'un client sans son accord écrit)")
        return
    p95, erreurs = float(mesure.get("p95_ms", 0)), float(mesure.get("taux_erreurs", 0))
    depasse = []
    if p95 > seuil("charge_p95_ms"):
        depasse.append(f"p95 {p95:.0f} ms pour un seuil de {seuil('charge_p95_ms'):.0f} ms")
    if erreurs > seuil("charge_erreurs_pct"):
        depasse.append(f"{erreurs:.1f} % d'erreurs pour un seuil de {seuil('charge_erreurs_pct'):g} %")
    if depasse:
        yield C09.constat(".sendo/charge.json", 1,
                          f"sous charge ({mesure.get('utilisateurs')} utilisateurs, {mesure.get('url')}, {str(mesure.get('date', ''))[:10]}, "
                          f"{mesure.get('outil')}) : {' ; '.join(depasse)}", confiance=Confiance.SURE)


def _exemple_c09(p95: float, erreurs: int) -> dict[str, str]:
    m = {"url": "http://localhost:8000/", "outil": "k6", "utilisateurs": 50, "duree_s": 30, "requetes": 3000, "erreurs": erreurs,
         "p50_ms": p95 / 3, "p95_ms": p95, "p99_ms": p95 * 1.4, "max_ms": p95 * 2, "date": "2026-12-01T10:00:00+01:00",
         "cible": "localhost", "taux_erreurs": round(100 * erreurs / 3000, 2), "debit": 100.0}
    return _ex.projet({".sendo/charge.json": json.dumps(m, indent=2)})


C09 = Regle(
    id="C09", titre="Temps de réponse sous charge au-dessus du seuil fixé pour le projet", gravite=Gravite.ELEVEE, owasp=(), methode="C",
    motif="dernier « sendo charge » (k6, sinon mesure de secours) : p95 au-dessus de charge_p95_ms ou erreurs au-dessus de "
          "charge_erreurs_pct ; sans mesure, un projet serveur reçoit une ligne « non mesurée »",
    conditions="localhost ou préproduction déclarée ; la production d'un client seulement avec son accord écrit",
    correctif="trouver le goulot avec le test de charge (requêtes en boucle, index, cache), puis relancer « sendo charge »",
    exemple_vulnerable=_exemple_c09(2400, 90),
    exemple_sain=_exemple_c09(140, 0),
    detecter=detecter_c09, portee="projet", phase=4,
)

ACTIVES = [S12, C09]
