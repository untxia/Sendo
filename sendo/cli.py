"""Commandes ``sendo``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from ikerle.modeles import Gravite
from ikerle.moteur import Reglages, dossier_etat, journaliser
from ikerle.rapport import ligne_courte

from . import __version__, charge, demarrage, demo, dette, evals, rapport
from .couts import DATE_TARIFS
from .mesures import SEUILS_PAR_DEFAUT, TYPES_PROJET
from .regles import CATALOGUE, FAMILLES, SENDO
from .verification import Verification, verifier

PREVUES = {
    "corrige": "prépare une refactorisation, pour validation",
}


def _sortie_utf8() -> None:
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def enregistrer(v: Verification) -> None:
    """Dernier rapport, historique des notes et journal dans .sendo/ (ignoré par git)."""
    r = v.resultat
    dossier = dossier_etat(r.racine, SENDO)
    ligne = {"date": r.date, "note": v.note_globale, **{k: n for k, n in v.notes.items()},
             **{g.libelle: n for g, n in r.compte().items()}, "tokens": r.tokens}
    with open(dossier / "historique.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    donnees = rapport.en_json(v)
    donnees["tendance"] = dette.tendance(r.racine, Reglages.charger(r.racine, SENDO).brut).en_json()
    (dossier / "dernier-rapport.json").write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    outils = ", ".join(ex.outil for ex in v.journal.executions) or "aucun outil"
    journaliser(r.racine, f"verifie {r.nb_fichiers} fichiers, {len(r.ouverts)} problèmes ouverts, {len(r.ignores)} ignorés, "
                          f"notes {v.notes}, outils : {outils}, {r.tokens} token", SENDO)


def cmd_verifie(args: argparse.Namespace) -> int:
    racine = Path(args.dossier).resolve()
    if not racine.is_dir():
        print(f"sendo : dossier introuvable : {racine}", file=sys.stderr)
        return 2
    reglages = Reglages.charger(racine, SENDO)
    v = verifier(racine, changed=args.changed, reglages=reglages)
    if args.ia:
        from .revue import revoir

        revoir(v, args.ia, args.budget)
    texte = rapport.rendre(v, args.format)
    if args.sortie:
        Path(args.sortie).write_text(texte + ("" if texte.endswith("\n") else "\n"), encoding="utf-8")
        print(f"Rapport écrit dans {args.sortie} · note {v.note_globale}/100")
    else:
        print(texte)
    if not args.sans_ecriture:
        enregistrer(v)
    type_projet = TYPES_PROJET.get(str(reglages.brut.get("type", "")).lower())
    seuil_texte = args.echec_sur or reglages.echec_sur or (type_projet.echec_sur if type_projet else None)
    seuil = Gravite.depuis_texte(seuil_texte) if seuil_texte else None
    return 1 if v.echoue(seuil) else 0


def cmd_rapport(args: argparse.Namespace) -> int:
    racine = Path(args.dossier).resolve()
    chemin = racine / SENDO.dossier / "dernier-rapport.json"
    if args.dernier:
        if not chemin.is_file():
            print(f"sendo : aucun rapport enregistré dans {racine} ; lancer d'abord sendo verifie (0 token)", file=sys.stderr)
            return 2
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
        print(json.dumps(donnees, ensure_ascii=False, indent=2) if args.format == "json" else rapport.court_depuis_json(donnees))
        return 0
    if args.format == "json" and chemin.is_file():
        print(chemin.read_text(encoding="utf-8"))
        return 0
    print(rapport.rendre(verifier(racine), args.format))
    return 0


def cmd_regles(args: argparse.Namespace) -> int:
    regles = [r for r in CATALOGUE if args.toutes or r.active]
    if args.famille:
        regles = [r for r in regles if r.famille == args.famille.upper()]
    famille = None
    for r in regles:
        if r.famille != famille:
            famille = r.famille
            print(f"\n{famille}. {FAMILLES[famille]}")
        etat = "active" if r.active else f"phase {r.phase}"
        print(f"  {r.id}  {r.gravite.libelle:<8} {r.methode:<4} {etat:<8} {r.titre}")
    actives = sum(1 for r in CATALOGUE if r.active)
    print(f"\n{actives} vérifications actives sur {len(CATALOGUE)} au catalogue.")
    seuils = ", ".join(f"{k} {v}" for k, v in SEUILS_PAR_DEFAUT.items())
    print(f"Seuils par défaut (réglables dans .sendo.json, clé « seuils ») : {seuils}.")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    dossier = Path(args.dossier).resolve() if args.dossier else None
    bilan = demo.lancer(dossier, garder=args.garder or dossier is not None)
    print(f"Sendo demo · {len(bilan.fragiles)} vérifications, un petit projet fragile et un sain pour chacune\n")
    for regle in SENDO.regles_actives():
        trouve = any(c.regle == regle.id for c in bilan.fragiles[regle.id].resultat.ouverts)
        alertes = len(bilan.sains[regle.id].resultat.ouverts)
        sain = "rien à signaler" if not alertes else f"{alertes} fausse(s) alerte(s)"
        print(f"  {regle.id}  {regle.titre[:46]:<46}  fragile : {'trouvé' if trouve else 'MANQUÉ':<7}  sain : {sain}")
    print("\nCe que chaque vérification trouve sur son projet fragile :")
    for rid, v in bilan.fragiles.items():
        for c in v.resultat.ouverts:
            if c.regle == rid:
                print(f"  {ligne_courte(c)}")
    if bilan.couts:
        print(f"\nCoût par requête estimé sur les projets sains (tarifs du {DATE_TARIFS}) :")
        for rid, c in bilan.couts:
            print(f"  {rid} · {c.en_mots()}")
    trouvees = len(bilan.fragiles) - len(bilan.manquees)
    phase = max(r.phase for r in SENDO.regles_actives()) + (1 if bilan.tendances else 0)
    print(f"\nPorte de la phase {phase} : {trouvees}/{len(bilan.fragiles)} problèmes trouvés"
          + (f" (manqués : {', '.join(bilan.manquees)})" if bilan.manquees else ""))
    print(f"                      {len(bilan.fausses_alertes)} fausse alerte sur les projets sains"
          + (f" ({'; '.join(bilan.fausses_alertes)})" if bilan.fausses_alertes else ""))
    if not bilan.cout_affiche:
        print("                      coût par requête NON chiffré sur l'exemple de C10")
    for genre, passage in bilan.passages.items():
        print(f"                      évals rejouées ({genre}) : {passage.resume()}")
    if bilan.mesure_charge:
        print(f"                      charge en local : {bilan.mesure_charge.en_mots()}")
    if bilan.charge_refusee:
        print("                      adresse de production refusée sans accord écrit")
    for genre, tendance in bilan.tendances.items():
        print(f"                      dette ({genre}) : {tendance.sens}" + (f" · {tendance.baisses[0]}" if tendance.baisses else ""))
    print(f"                      {bilan.duree:.1f} s, 0 token")
    print("Porte franchie." if bilan.porte_franchie else "Porte NON franchie.")
    if args.garder or dossier is not None:
        print(f"Projets de démonstration conservés dans {bilan.dossier}")
    return 0 if bilan.porte_franchie else 1


def _triage(racine: Path, ia: Optional[str], budget: int):
    if not ia:
        return None
    from ikerle.triage_ia import TriageIA

    return TriageIA(racine, SENDO, ia=ia, budget=budget)


def cmd_evals(args: argparse.Namespace) -> int:
    if args.exemple:
        print("# Une ligne par question dans evals/<agent>.jsonl (10 à 20 au départ, une de plus à chaque bug trouvé) :")
        print(json.dumps(evals.EXEMPLE, ensure_ascii=False))
        print('# Clés : question, entree, schema, contient, contient_un, interdit, outil {"nom", "parametres"}, refuse, '
              "max_jetons, max_ms, libre (jugé seulement avec --ia). « re:… » = expression régulière.")
        print('# Dans .sendo.json : "agents": {"<agent>": {"commande": ["node", "evals/lancer.mjs"], "suivre": ["src/agent.mjs", "prompts/*"]}}')
        return 0
    racine = Path(args.dossier).resolve()
    agents = [args.agent] if args.agent else evals.agents_du_projet(racine)
    if not agents:
        print(f"sendo : aucun fichier evals/<agent>.jsonl dans {racine} ; modèle : sendo evals --exemple", file=sys.stderr)
        return 2
    reglages = Reglages.charger(racine, SENDO).brut
    triage = _triage(racine, args.ia, args.budget)
    code = 0
    for agent in agents:
        if not (racine / "evals" / f"{agent}.jsonl").is_file():
            print(f"sendo : evals/{agent}.jsonl introuvable", file=sys.stderr)
            code = 2
            continue
        reponses = Path(args.reponses).resolve() if args.reponses else None
        passage = evals.rejouer(racine, agent, reglages, reponses=reponses, triage=triage)
        print(passage.resume() + (f" · réponses enregistrées : {args.reponses}" if reponses else ""))
        for j in passage.jugements:
            etat = "ok   " if j.reussi else "ÉCHEC"
            details = "; ".join(j.echecs) if j.echecs else ""
            reste = f" (non jugé : {'; '.join(j.non_juges)})" if j.non_juges else ""
            print(f"  {etat} {j.question.id}" + (f" : {details}" if details else "") + reste)
        for e in passage.erreurs:
            print(f"! {e}")
        if not args.sans_ecriture:
            evals.enregistrer(racine, passage)
            journaliser(racine, passage.resume(), SENDO)
        code = max(code, 1 if passage.echecs else 0)
    if triage is not None:
        triage.enregistrer()
        print("IA : " + triage.message)
    return code


def cmd_charge(args: argparse.Namespace) -> int:
    racine = Path(args.dossier).resolve()
    reglages = Reglages.charger(racine, SENDO).brut
    seuils = dict(SEUILS_PAR_DEFAUT, **{k: v for k, v in (reglages.get("seuils") or {}).items() if isinstance(v, (int, float))})
    if args.seuil_ms:
        seuils["charge_p95_ms"] = args.seuil_ms
    try:
        mesure = charge.lancer(args.url, reglages, racine, chemins=args.chemin, utilisateurs=args.utilisateurs, duree=args.duree,
                               seuils=seuils, forcer_secours=args.secours, en_tetes=args.entete, debit=args.debit)
    except PermissionError as e:
        print(f"sendo : test de charge refusé. {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"sendo : {e} (les en-têtes de .sendo.json écrivent « ${{NOM}} » au lieu de la clé)", file=sys.stderr)
        return 2
    print(f"Sendo charge · {mesure.url} ({mesure.cible}) · {mesure.en_mots()}")
    for d in mesure.depassements:
        print(f"ELEVEE C09 {d} → trouver le goulot (requêtes en boucle, index, cache), puis relancer sendo charge")
    if mesure.avertissement:
        print(f"! {mesure.avertissement}")
    if mesure.note:
        print(f"! {mesure.note}")
    if not mesure.depassements:
        print(f"Sous les seuils : p95 ≤ {mesure.seuil_p95_ms:.0f} ms, erreurs ≤ {mesure.seuil_erreurs_pct:g} %.")
    if not args.sans_ecriture:
        charge.enregistrer(racine, mesure)
        journaliser(racine, f"charge {mesure.url} : {mesure.en_mots()}", SENDO)
    return 1 if mesure.depassements else 0


def cmd_dette(args: argparse.Namespace) -> int:
    dossiers = [Path(d).resolve() for d in (args.dossiers or ["."])]
    racines: list[Path] = []
    for d in dossiers:
        if not d.is_dir():
            print(f"sendo : dossier introuvable : {d}", file=sys.stderr)
            return 2
        trouves = dette.trouver_projets(d)
        racines += trouves or [d]
    tendances = [dette.tendance(r, Reglages.charger(r, SENDO).brut) for r in dict.fromkeys(racines)]
    if args.format == "json":
        print(json.dumps([t.en_json() for t in tendances], ensure_ascii=False, indent=2))
    else:
        blocs = [dette.en_texte(t, args.mois) for t in tendances]
        if len(tendances) > 1:
            blocs.append(dette.bilan_en_texte(tendances))
        print("\n\n".join(blocs))
    if not any(t.mesures for t in tendances):
        return 2
    return 1 if args.echec_si_baisse and any(t.baisses for t in tendances) else 0


def cmd_init(args: argparse.Namespace) -> int:
    racine = Path(args.dossier).resolve()
    if not racine.is_dir():
        print(f"sendo : dossier introuvable : {racine}", file=sys.stderr)
        return 2
    plan, devine = demarrage.plan(racine, args.type)
    choisi = args.type or devine.type
    t = TYPES_PROJET[choisi]
    origine = (f"choisi (deviné : {devine.type}, {devine.raison})" if args.type and args.type != devine.type
               else f"deviné : {devine.raison} ; autre choix : --type {' | '.join(TYPES_PROJET)}" if not args.type else "choisi")
    print(f"Sendo init · {racine.name} · type {choisi}, {origine}")
    print(f"  {t.nom} : {t.regle} ; « sendo verifie » échoue à partir de la gravité « {Gravite.depuis_texte(t.echec_sur).libelle} »")
    print("\n".join(plan.lignes()))
    if not plan.a_faire:
        print("Rien à créer : tout est déjà en place.")
        return 0
    if not args.appliquer:
        commande = f"sendo init {args.dossier}" + (f" --type {args.type}" if args.type else "") + " --appliquer"
        print(f"Rien n'est écrit. Pour créer les lignes « + » (aucun fichier existant n'est écrasé) : {commande}")
        return 0
    ecrits = plan.appliquer()
    print(f"Écrit : {', '.join(ecrits)}")
    journaliser(racine, f"init type {choisi} : {', '.join(ecrits)}", SENDO)
    if args.sans_mesure:
        return 0
    v = verifier(racine, reglages=Reglages.charger(racine, SENDO))
    enregistrer(v)
    print("Première mesure : " + rapport.court(v).splitlines()[0])
    return 0


def cmd_prevue(args: argparse.Namespace) -> int:
    print(f"sendo {args.commande} ({PREVUES[args.commande]}) n'est pas encore construite : elle n'est dans aucune des cinq phases du plan.",
          file=sys.stderr)
    return 2


def _commandes_phase_4(sous: argparse._SubParsersAction) -> None:
    """Commandes qui font tourner le projet : questions de référence des agents et test de charge."""
    e = sous.add_parser("evals", help="rejoue les questions de référence d'un agent et les juge sans IA")
    e.add_argument("agent", nargs="?", help="nom de l'agent (evals/<agent>.jsonl) ; tous par défaut")
    e.add_argument("--dossier", default=".", help="dossier du projet")
    e.add_argument("--reponses", help="juger des réponses enregistrées (JSONL : id, reponse…) au lieu d'interroger l'agent")
    e.add_argument("--ia", choices=["ollama", "haiku"], help="juger aussi les critères « libre » avec l'IA")
    e.add_argument("--budget", type=int, default=20000, help="plafond de tokens de l'IA (défaut 20000)")
    e.add_argument("--exemple", action="store_true", help="afficher un modèle de question et de réglage")
    e.add_argument("--sans-ecriture", action="store_true", help="ne rien écrire dans .sendo/")
    e.set_defaults(fonction=cmd_evals)

    c = sous.add_parser("charge", help="test de charge en local ou en préproduction (k6, sinon mesure de secours)")
    c.add_argument("--url", required=True, help="http://localhost:3000 ou une préproduction déclarée dans .sendo.json")
    c.add_argument("--dossier", default=".", help="dossier du projet (réglages et résultats)")
    c.add_argument("--chemin", action="append", help="chemin à appeler (répétable) ; défaut : charge.chemins de .sendo.json, sinon /")
    c.add_argument("--utilisateurs", type=int, default=20, help="utilisateurs simultanés (défaut 20)")
    c.add_argument("--duree", type=float, default=30, help="durée en secondes (défaut 30)")
    c.add_argument("--seuil-ms", type=float, help="seuil du p95 en millisecondes (défaut : charge_p95_ms, 500)")
    c.add_argument("--debit", type=float, help="requêtes par seconde au total (par défaut : au plus vite)")
    c.add_argument("--entete", action="append", help="en-tête « Nom: valeur » (répétable) ; « ${VAR} » lu dans l'environnement")
    c.add_argument("--secours", action="store_true", help="mesure de secours de Sendo même si k6 est installé")
    c.add_argument("--sans-ecriture", action="store_true", help="ne rien écrire dans .sendo/")
    c.set_defaults(fonction=cmd_charge)


def _commande_init(sous: argparse._SubParsersAction) -> None:
    i = sous.add_parser("init", help="démarrage d'un projet : type, réglages, evals/, intégration continue, consignes (pour validation)")
    i.add_argument("dossier", nargs="?", default=".")
    i.add_argument("--type", choices=list(TYPES_PROJET), help="type du projet ; deviné par défaut")
    i.add_argument("--appliquer", action="store_true", help="créer les fichiers proposés (sans rien écraser)")
    i.add_argument("--sans-mesure", action="store_true", help="ne pas lancer la première mesure après --appliquer")
    i.set_defaults(fonction=cmd_init)


def analyseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sendo", description="Sendo vérifie que le code est solide, modifiable à souhait et scalable. Outils gratuits d'abord : 0 token.")
    p.add_argument("--version", action="version", version=f"sendo {__version__}")
    sous = p.add_subparsers(dest="commande", required=True)

    s = sous.add_parser("verifie", help="lance toutes les vérifications sauf la charge (0 token)")
    s.add_argument("dossier", nargs="?", default=".")
    s.add_argument("--changed", action="store_true", help="seulement les fichiers modifiés (git) : linter et types, sans les tests")
    s.add_argument("--format", choices=["court", "markdown", "json"], default="court")
    s.add_argument("--sortie", help="écrire le rapport dans ce fichier")
    s.add_argument("--echec-sur", choices=["critique", "elevee", "moyenne", "faible"], help="code de sortie 1 à partir de cette gravité")
    s.add_argument("--ia", choices=["ollama", "haiku"], help="revue IA des cas « à vérifier » : Ollama d'abord, Haiku en secours")
    s.add_argument("--budget", type=int, default=20000, help="plafond de tokens de la revue IA (défaut 20000)")
    s.add_argument("--sans-ecriture", action="store_true", help="ne rien écrire dans .sendo/")
    s.set_defaults(fonction=cmd_verifie)

    r = sous.add_parser("rapport", help="rapport court, Markdown ou JSON")
    r.add_argument("dossier", nargs="?", default=".")
    r.add_argument("--format", choices=["court", "markdown", "json"], default="court")
    r.add_argument("--dernier", action="store_true",
                   help="relire le dernier rapport enregistré sans rien relancer (court ou JSON) : pour les agents de Buruzagi")
    r.set_defaults(fonction=cmd_rapport)

    t = sous.add_parser("dette", help="évolution des notes dans le temps, alerte si un projet se dégrade (0 token)")
    t.add_argument("dossiers", nargs="*", help="projets, ou un dossier qui les contient (deux niveaux) ; défaut : .")
    t.add_argument("--format", choices=["court", "json"], default="court")
    t.add_argument("--mois", type=int, default=6, help="mois affichés (défaut 6)")
    t.add_argument("--echec-si-baisse", action="store_true", help="code de sortie 1 si une note baisse d'un mois à l'autre")
    t.set_defaults(fonction=cmd_dette)

    g = sous.add_parser("regles", help="liste des vérifications et des seuils")
    g.add_argument("--famille", help="une seule promesse : S, M ou C")
    g.add_argument("--toutes", action="store_true", help="inclure les vérifications des phases suivantes")
    g.set_defaults(fonction=cmd_regles)

    d = sous.add_parser("demo", help="crée de petits projets fragiles et sains, et les vérifie")
    d.add_argument("--dossier", help="créer les projets ici au lieu d'un dossier temporaire")
    d.add_argument("--garder", action="store_true", help="conserver les projets de démonstration")
    d.set_defaults(fonction=cmd_demo)

    _commandes_phase_4(sous)
    _commande_init(sous)

    for nom, description in PREVUES.items():
        x = sous.add_parser(nom, help=f"{description} (pas encore construite)")
        x.set_defaults(fonction=cmd_prevue)
    return p


def main(argv: Optional[list[str]] = None) -> int:
    _sortie_utf8()
    parseur = analyseur()
    args, inconnus = parseur.parse_known_args(argv)
    if inconnus and args.fonction is not cmd_prevue:
        parseur.error(f"arguments non reconnus : {' '.join(inconnus)}")
    return args.fonction(args)


if __name__ == "__main__":
    sys.exit(main())
