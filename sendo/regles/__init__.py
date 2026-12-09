"""Catalogue de Sendo : 34 vérifications réparties entre les trois promesses."""

from __future__ import annotations

from ikerle.modeles import Profil, Regle

from .. import __version__
from . import a_venir, agents, base, conception, cout_ia, livraison, modifiable, rejeux, robustesse, serveur, solide

FAMILLES = {
    "S": "Solide : ça ne se casse pas",
    "M": "Modifiable à souhait",
    "C": "Scalable : ça tient la charge",
}
PROMESSES = {"S": "solide", "M": "modifiable", "C": "scalable"}
ORDRE = {"S": 0, "M": 1, "C": 2}

CATALOGUE: list[Regle] = sorted(solide.ACTIVES + robustesse.ACTIVES + livraison.ACTIVES + modifiable.ACTIVES + conception.ACTIVES
                              + base.ACTIVES + serveur.ACTIVES + agents.ACTIVES + cout_ia.ACTIVES + rejeux.ACTIVES
                              + a_venir.REGLES, key=lambda r: (ORDRE[r.id[0]], r.id))
PAR_ID: dict[str, Regle] = {r.id: r for r in CATALOGUE}

SENDO = Profil(
    nom="sendo", titre="Sendo", version=__version__, motif_id=r"[SMC]\d{2}", catalogue=tuple(CATALOGUE),
    objectif=80, mot=("problème", "problèmes"), feminin=False,
)


def regles_actives() -> list[Regle]:
    return [r for r in CATALOGUE if r.active]
