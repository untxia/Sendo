"""Projets dont le code est dans un sous-dossier (server/, apps/api/) : Sendo doit y lancer les tests."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from sendo import demo
from sendo.adaptateurs import js
from sendo.sous_dossiers import dossiers_js, dossiers_tests_python
from sendo.verification import verifier

NODE = js.node_disponible()
PAQUET = json.dumps({"name": "serveur", "type": "module", "scripts": {"test": "node --test", "typecheck": "tsc --noEmit"}})
CODE_JS = "export function doubler(x) {\n  return x * 2;\n}\n"
TEST_JS = ("import test from 'node:test';\nimport assert from 'node:assert';\nimport { doubler } from '../src/calcul.js';\n"
           "test('double', () => assert.equal(doubler(2), 4));\n")
CODE_PY = 'def doubler(x: int) -> int:\n    """Double."""\n    return x * 2\n'
TEST_PY = ("import unittest\n\nfrom calcul import doubler\n\n\nclass TestCalcul(unittest.TestCase):\n"
           "    def test_double(self) -> None:\n        self.assertEqual(doubler(2), 4)\n")


class TestSousDossiers(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="sendo-sous-"))
        self.addCleanup(shutil.rmtree, self.dossier, ignore_errors=True)

    def verifier(self, fichiers):
        demo.ecrire(self.dossier, fichiers)
        return verifier(self.dossier)

    def constats(self, v, regle):
        return [c for c in v.resultat.ouverts if c.regle == regle]

    @unittest.skipIf(NODE is None, "Node.js absent")
    def test_js_lance_dans_server(self):
        v = self.verifier({"server/package.json": PAQUET, "server/src/calcul.js": CODE_JS, "server/tests/calcul.test.js": TEST_JS})
        suite, = v.mesures.suites
        self.assertEqual((suite.lanceur, suite.total, suite.nb_echecs, suite.erreur), ("node --test (server)", 1, 0, ""))
        self.assertIn("server/src/calcul.js", suite.couverture)
        self.assertFalse([a for a in v.journal.absents if a.verification == "S02"])

    @unittest.skipIf(NODE is None, "Node.js absent")
    def test_echec_js_donne_le_chemin_du_projet(self):
        v = self.verifier({"server/package.json": PAQUET, "server/src/calcul.js": CODE_JS,
                           "server/tests/calcul.test.js": TEST_JS.replace(", 4)", ", 5)")})
        constat, = self.constats(v, "S02")
        self.assertEqual(constat.chemin, "server/tests/calcul.test.js")

    def test_python_lance_dans_apps_api(self):
        v = self.verifier({"apps/api/setup.cfg": "[metadata]\nname = api\n", "apps/api/calcul.py": CODE_PY,
                           "apps/api/tests/__init__.py": "", "apps/api/tests/test_calcul.py": TEST_PY})
        suite, = v.mesures.suites
        self.assertTrue(suite.lanceur.endswith("(apps/api)"), suite.lanceur)
        self.assertEqual((suite.total, suite.nb_echecs, suite.erreur), (1, 0, ""))
        self.assertIn("apps/api/calcul.py", v.mesures.couverture)

    def test_scripts_npm_du_sous_dossier_connus(self):
        v = self.verifier({"README.md": "# Projet\n", "CLAUDE.md": "`cd server && npm run typecheck`, puis `npm run fantome`.\n",
                           "server/package.json": PAQUET, "server/src/calcul.js": CODE_JS})
        constat, = self.constats(v, "M11")
        self.assertIn("fantome", constat.message)
        self.assertNotIn("typecheck", constat.message)

    def test_racine_prioritaire(self):
        chemins = ["package.json", "server/package.json"]
        self.assertEqual(dossiers_js(self.dossier, chemins, {"scripts": {"test": "vitest run"}}), [""])
        self.assertEqual(dossiers_js(self.dossier, chemins, {}), ["", "server"])
        tests = ["apps/api/tests/test_a.py"]
        self.assertEqual(dossiers_tests_python(["pyproject.toml", "apps/api/pyproject.toml"], tests), [""])
        self.assertEqual(dossiers_tests_python(["apps/api/pyproject.toml"], [*tests, "outils/test_b.py"]), [""])


if __name__ == "__main__":
    unittest.main()
