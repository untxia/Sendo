"""``sendo demo`` : un petit projet fragile et un projet sain par vérification, puis la porte de la phase en cours."""

from __future__ import annotations

import datetime as dt
import json
import shutil
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ikerle.moteur import Reglages

from . import charge, dette, evals
from .mesures import Options
from .regles import SENDO
from .verification import Verification, verifier


@dataclass
class BilanDemo:
    dossier: Path
    fragiles: dict[str, Verification] = field(default_factory=dict)
    sains: dict[str, Verification] = field(default_factory=dict)
    duree: float = 0.0
    passages: dict = field(default_factory=dict)  # « fragile » ou « sain » → passage réel des évals de S12
    mesure_charge: Optional[charge.MesureCharge] = None
    charge_refusee: str = ""  # message du refus sur une adresse de production
    tendances: dict = field(default_factory=dict)  # « fragile » ou « sain » → Tendance de sendo dette

    @property
    def manquees(self) -> list[str]:
        """Vérifications qui ne trouvent pas le problème de leur propre projet fragile."""
        return [rid for rid, v in self.fragiles.items() if not any(c.regle == rid for c in v.resultat.ouverts)]

    @property
    def fausses_alertes(self) -> list[str]:
        """Tout problème signalé sur un projet sain est une fausse alerte."""
        return [f"{rid} : {c.regle} {c.chemin}:{c.ligne}" for rid, v in self.sains.items() for c in v.resultat.ouverts]

    @property
    def couts(self) -> list[tuple[str, object]]:
        """Coût par requête estimé sur les projets sains (rule, CoutAppel)."""
        return [(rid, c) for rid, v in self.sains.items() for c in v.couts]

    @property
    def cout_affiche(self) -> bool:
        """La porte de la phase 3 demande un coût par requête chiffré (tarif connu) sur l'exemple de C10."""
        actives = {r.id for r in SENDO.regles_actives()}
        return "C10" not in actives or any(rid == "C10" and c.cout_max is not None for rid, c in self.couts)

    @property
    def evals_jugees(self) -> bool:
        """Porte de la phase 4 : les évals rejouées pour de vrai, jugées par règles (0 token), trouvent l'échec et seulement lui."""
        fragile, sain = self.passages.get("fragile"), self.passages.get("sain")
        return bool(fragile and sain and fragile.echecs and not sain.echecs and fragile.jetons_ia == sain.jetons_ia == 0)

    @property
    def charge_testee(self) -> bool:
        m = self.mesure_charge
        return bool(m and m.requetes and not m.erreurs and self.charge_refusee)

    @property
    def dette_suivie(self) -> bool:
        """Porte de la phase 5 : la baisse d'un mois à l'autre est signalée, la progression ne l'est pas."""
        fragile, sain = self.tendances.get("fragile"), self.tendances.get("sain")
        return bool(fragile and sain and fragile.baisses and fragile.sens == "se dégrade" and not sain.baisses)

    @property
    def porte_franchie(self) -> bool:
        actives = {r.id for r in SENDO.regles_actives()}
        phase4 = "S12" not in actives or (self.evals_jugees and self.charge_testee)
        return not self.manquees and not self.fausses_alertes and self.cout_affiche and phase4 and self.dette_suivie


def ecrire(dossier: Path, fichiers: dict[str, str]) -> None:
    for relatif, contenu in fichiers.items():
        chemin = dossier / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(contenu, encoding="utf-8")


def construire(dossier: Path) -> None:
    for regle in SENDO.regles_actives():
        ecrire(dossier / "fragile" / regle.id, regle.exemple_vulnerable)
        ecrire(dossier / "sain" / regle.id, regle.exemple_sain)
    (dossier / "LISEZMOI.txt").write_text(
        "Projets créés par « sendo demo ».\n"
        "fragile/<ID>/ contient le problème de la vérification <ID>, sain/<ID>/ sa version corrigée.\n",
        encoding="utf-8",
    )


class _Rapide(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        self.wfile.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/plain\r\ncontent-length: 2\r\n\r\nok")


def tester_charge(bilan: BilanDemo, dossier: Path) -> None:
    """Un vrai test de charge, court, sur un petit serveur lancé en local ; puis le refus d'une adresse de production."""
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), _Rapide)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{serveur.server_address[1]}/"
        bilan.mesure_charge = charge.lancer(url, {}, dossier, utilisateurs=5, duree=1.5)
    finally:
        serveur.shutdown()
        serveur.server_close()
    try:
        charge.lancer("https://boutique-du-client.example/", {}, dossier, duree=1)
    except PermissionError as e:
        bilan.charge_refusee = str(e)


def rejouer_evals(bilan: BilanDemo, dossier: Path) -> None:
    """Questions de référence de S12 rejouées pour de vrai sur l'agent de démonstration, jugées sans IA."""
    for genre in ("fragile", "sain"):
        projet = dossier / genre / "S12"
        if (projet / "evals").is_dir():
            reglages = json.loads((projet / ".sendo.json").read_text(encoding="utf-8"))
            passage = evals.rejouer(projet, "assistant", reglages)
            evals.enregistrer(projet, passage)
            bilan.passages[genre] = passage


HISTORIQUES = {
    # Deux mois de mesures : le projet fragile perd 12 points de Modifiable et gagne un problème élevé ; le sain progresse.
    "fragile": [("2026-10-28T09:00:00+00:00", 92, 95, 90, 0), ("2026-11-27T09:00:00+00:00", 90, 93, 90, 0),
                ("2026-12-02T09:00:00+00:00", 90, 81, 90, 1)],
    "sain": [("2026-11-27T09:00:00+00:00", 85, 88, 90, 0), ("2026-12-02T09:00:00+00:00", 90, 91, 92, 0)],
}


def suivre_dette(bilan: BilanDemo, dossier: Path) -> None:
    """Historique de deux mois écrit à la main, puis lu par sendo dette comme celui d'un vrai projet."""
    for genre, lignes in HISTORIQUES.items():
        racine = dossier / "dette" / genre
        etat = racine / SENDO.dossier
        etat.mkdir(parents=True, exist_ok=True)
        with open(etat / "historique.jsonl", "w", encoding="utf-8") as f:
            for date, solide, modifiable, scalable, elevees in lignes:
                f.write(json.dumps({"date": date, "note": min(solide, modifiable, scalable), "solide": solide, "modifiable": modifiable,
                                    "scalable": scalable, "critique": 0, "élevée": elevees, "moyenne": 1, "faible": 0, "tokens": 0},
                                   ensure_ascii=False) + "\n")
        bilan.tendances[genre] = dette.tendance(racine, maintenant=dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc))


def lancer(dossier: Optional[Path] = None, garder: bool = False, options: Optional[Options] = None) -> BilanDemo:
    debut = time.perf_counter()
    temporaire = dossier is None
    dossier = Path(tempfile.mkdtemp(prefix="sendo-demo-")) if dossier is None else dossier
    dossier.mkdir(parents=True, exist_ok=True)
    bilan = BilanDemo(dossier=dossier)
    try:
        construire(dossier)
        if any(r.id == "S12" for r in SENDO.regles_actives()):
            rejouer_evals(bilan, dossier)
            tester_charge(bilan, dossier)
        suivre_dette(bilan, dossier)
        for regle in SENDO.regles_actives():
            for genre, cible in (("fragile", bilan.fragiles), ("sain", bilan.sains)):
                o = Options(force_lanceur_python=options.force_lanceur_python, force_couverture=options.force_couverture) if options else None
                cible[regle.id] = verifier(dossier / genre / regle.id, reglages=Reglages.charger(dossier / genre / regle.id, SENDO), options=o)
        bilan.duree = time.perf_counter() - debut
        return bilan
    finally:
        if temporaire and not garder:
            shutil.rmtree(dossier, ignore_errors=True)
