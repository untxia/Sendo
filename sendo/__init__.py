"""Sendo : vérifie que le code de mes projets est solide, modifiable à souhait et scalable.

Sendo est construit sur le moteur d'Ikerle (règles, ignores, rapports) au lieu de le recopier.
Installation : ``pip install -e ../ikerle`` puis ``pip install -e .``.
"""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "0.3.0"


def _trouver_ikerle() -> None:
    """Si Ikerle n'est pas installé, utilise le dossier ``ikerle`` voisin (même parent que ``sendo``)."""
    try:
        import ikerle  # noqa: F401
        return
    except ImportError:
        pass
    voisin = Path(__file__).resolve().parent.parent.parent / "ikerle"
    if (voisin / "ikerle" / "moteur.py").is_file():
        sys.path.insert(0, str(voisin))
        return
    raise ImportError(
        "Sendo a besoin du moteur d'Ikerle : clone-le à côté de sendo puis lance « pip install -e ../ikerle »."
    )


_trouver_ikerle()
