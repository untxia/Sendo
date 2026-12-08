"""Couverture de secours, quand coverage.py n'est pas installé : bibliothèque standard seulement.

Lancé par Sendo avec l'interpréteur du projet :
    python _traceur.py <racine> <sortie.json> pytest|unittest [arguments...]

Il enregistre les lignes exécutées des fichiers Python du projet pendant les tests, puis écrit
``{"lignes": {"chemin/relatif.py": [1, 2, ...]}, "code": <code de sortie des tests>}``.
Il n'importe rien de Sendo : le projet n'a pas besoin que Sendo soit installé.
"""

import json
import os
import runpy
import sys
import threading


def principal() -> None:
    racine = os.path.realpath(sys.argv[1])
    sortie = sys.argv[2]
    mode = sys.argv[3]
    arguments = sys.argv[4:]
    prefixe = racine + os.sep
    exclus = (os.sep + ".venv" + os.sep, os.sep + "venv" + os.sep, os.sep + "site-packages" + os.sep, os.sep + "node_modules" + os.sep)
    executees = {}
    connus = {}

    def cle(nom_fichier):
        """Chemin relatif du fichier s'il appartient au projet, sinon None (mis en cache)."""
        if nom_fichier in connus:
            return connus[nom_fichier]
        resultat = None
        if nom_fichier and not nom_fichier.startswith("<"):
            chemin = os.path.realpath(nom_fichier)
            if chemin.startswith(prefixe) and not any(e in chemin for e in exclus):
                resultat = os.path.relpath(chemin, racine).replace(os.sep, "/")
                executees.setdefault(resultat, set())
        connus[nom_fichier] = resultat
        return resultat

    def local(frame, evenement, _arg):
        if evenement == "line":
            executees[connus[frame.f_code.co_filename]].add(frame.f_lineno)
        return local

    def global_(frame, evenement, _arg):
        if evenement != "call":
            return None
        k = cle(frame.f_code.co_filename)
        if k is None:
            return None
        executees[k].add(frame.f_lineno)
        return local

    # Le dossier de ce script ne doit pas masquer les modules du projet.
    sys.path[0] = os.getcwd()
    sys.argv = [mode] + arguments
    code = 0
    threading.settrace(global_)
    sys.settrace(global_)
    try:
        runpy.run_module(mode, run_name="__main__", alter_sys=True)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally:
        sys.settrace(None)
        threading.settrace(None)
        with open(sortie, "w", encoding="utf-8") as f:
            json.dump({"lignes": {k: sorted(v) for k, v in executees.items()}, "code": code}, f)
    sys.exit(code)


if __name__ == "__main__":
    principal()
