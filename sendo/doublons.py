"""Code dupliqué : blocs de lignes significatives identiques, repérés par empreinte."""

from __future__ import annotations

import hashlib
import re

from .code import EXTENSIONS_JS, nettoyer_js

# ---------------------------------------------------------------------------
# Code dupliqué
# ---------------------------------------------------------------------------

TRIVIALES = re.compile(r"^(?:[{}()\[\];,]+|else:?|try:|finally:|pass|return;?|break;?|continue;?|\}\s*else\s*\{|\)\s*\{|\}\);?|\]\)?;?)$")
IMPORTS = re.compile(r"^(?:import\b|from\s+\S+\s+import\b|export\s+\{|const\s+\w+\s*=\s*require\()")
FENETRE = 6


def lignes_significatives(chemin: str, texte: str) -> list[tuple[int, str]]:
    """(numéro, ligne normalisée) sans lignes vides, commentaires, imports ni lignes triviales."""
    if chemin.endswith(EXTENSIONS_JS):
        texte = nettoyer_js(texte)
    resultat = []
    dans_docstring = False
    for i, ligne in enumerate(texte.splitlines(), 1):
        s = " ".join(ligne.split())
        if chemin.endswith(".py"):
            if s.startswith(('"""', "'''")):
                if not (len(s) > 3 and s.endswith(s[:3])):
                    dans_docstring = not dans_docstring
                continue
            if dans_docstring or s.startswith("#"):
                continue
        if not s or TRIVIALES.match(s) or IMPORTS.match(s) or s.startswith("@"):
            continue
        resultat.append((i, s))
    return resultat


def duplication(fichiers: dict[str, str]) -> tuple[int, int, list[tuple[str, int, str, int]]]:
    """(lignes dupliquées, lignes significatives, exemples (fichier, ligne, autre fichier, autre ligne))."""
    par_fichier = {c: lignes_significatives(c, t) for c, t in fichiers.items()}
    vus: dict[str, tuple[str, int]] = {}
    dupliquees: set[tuple[str, int]] = set()
    exemples: list[tuple[str, int, str, int]] = []
    for chemin in sorted(par_fichier):
        lignes = par_fichier[chemin]
        for k in range(len(lignes) - FENETRE + 1):
            fenetre = lignes[k:k + FENETRE]
            if sum(len(s) for _, s in fenetre) < 120:
                continue  # fenêtre trop courte pour être un vrai copier-coller
            cle = hashlib.blake2b("\n".join(s for _, s in fenetre).encode(), digest_size=12).hexdigest()
            if cle in vus:
                autre = vus[cle]
                if autre[0] == chemin and abs(autre[1] - fenetre[0][0]) < FENETRE:
                    continue
                if not any(d[0] == chemin and abs(d[1] - fenetre[0][0]) < 20 for d in exemples):
                    exemples.append((chemin, fenetre[0][0], autre[0], autre[1]))
                dupliquees.update((chemin, n) for n, _ in fenetre)
            else:
                vus[cle] = (chemin, fenetre[0][0])
    total = sum(len(v) for v in par_fichier.values())
    return len(dupliquees), total, exemples
