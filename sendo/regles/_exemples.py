"""Petits projets d'exemple : un projet sain commun, que chaque vérification modifie pour son exemple fragile.

Le projet sain doit passer toutes les vérifications actives : code annoté et testé, README, CLAUDE.md
et intégration continue qui lance les tests. Sa partie critique est calcul.py : les modules ajoutés par
les exemples ne comptent pas dans la couverture (S03).
"""

from __future__ import annotations

CODE = '''def doubler(x: int) -> int:
    """Renvoie le double de x."""
    return x * 2
'''
TEST = '''import unittest

from calcul import doubler


class TestCalcul(unittest.TestCase):
    def test_doubler(self) -> None:
        self.assertEqual(doubler(2), 4)
'''
README = "# Calcul\n\nPetit module de démonstration.\n\n```bash\npython -m unittest discover -s tests\n```\n"
CLAUDE = "# Calcul\n\n- Python 3.11, bibliothèque standard.\n- Avant de livrer : `python -m unittest discover -s tests`.\n"
CI = """name: tests
on: [push, pull_request]
jobs:
  tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: python -m unittest discover -s tests
"""

REGLAGES = '{\n  "parties_critiques": ["calcul.py"]\n}\n'


def projet(remplacer: dict[str, str] | None = None, retirer: tuple[str, ...] = ()) -> dict[str, str]:
    """Le projet sain ; ``remplacer`` change ou ajoute des fichiers, ``retirer`` en enlève."""
    fichiers = {
        "calcul.py": CODE,
        "tests/test_calcul.py": TEST,
        "README.md": README,
        "CLAUDE.md": CLAUDE,
        ".github/workflows/tests.yml": CI,
        ".sendo.json": REGLAGES,
        **(remplacer or {}),
    }
    return {k: v for k, v in fichiers.items() if k not in retirer}


MAIN = '''"""Point d'entrée."""

from outils import {noms}


def main() -> None:
    print({appel})


if __name__ == "__main__":
    main()
'''


def avec_outils(outils: str, noms: str, appel: str, **autres: str) -> dict[str, str]:
    """Projet sain plus un module outils.py utilisé par main.py."""
    return projet({"outils.py": outils, "main.py": MAIN.format(noms=noms, appel=appel), **autres})
