"""``sendo demo`` : un petit projet fragile et un projet sain par vérification, puis la porte de la phase en cours."""

from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ikerle.moteur import Reglages

from .mesures import Options
from .regles import SENDO
from .verification import Verification, verifier


@dataclass
class BilanDemo:
    dossier: Path
    fragiles: dict[str, Verification] = field(default_factory=dict)
    sains: dict[str, Verification] = field(default_factory=dict)
    duree: float = 0.0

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
    def porte_franchie(self) -> bool:
        return not self.manquees and not self.fausses_alertes and self.cout_affiche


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


def lancer(dossier: Optional[Path] = None, garder: bool = False, options: Optional[Options] = None) -> BilanDemo:
    debut = time.perf_counter()
    temporaire = dossier is None
    dossier = Path(tempfile.mkdtemp(prefix="sendo-demo-")) if dossier is None else dossier
    dossier.mkdir(parents=True, exist_ok=True)
    bilan = BilanDemo(dossier=dossier)
    try:
        construire(dossier)
        for regle in SENDO.regles_actives():
            for genre, cible in (("fragile", bilan.fragiles), ("sain", bilan.sains)):
                o = Options(force_lanceur_python=options.force_lanceur_python, force_couverture=options.force_couverture) if options else None
                cible[regle.id] = verifier(dossier / genre / regle.id, reglages=Reglages.charger(dossier / genre / regle.id, SENDO), options=o)
        bilan.duree = time.perf_counter() - debut
        return bilan
    finally:
        if temporaire and not garder:
            shutil.rmtree(dossier, ignore_errors=True)
