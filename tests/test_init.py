"""``sendo init`` : type de projet deviné, plan montré d'abord, rien d'écrasé ; effet du type sur S12, C09 et le code de sortie."""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ikerle.moteur import Reglages

from sendo import cli, demarrage, demo
from sendo.regles import SENDO
from sendo.verification import verifier

AGENT = 'import anthropic\nclient = anthropic.Anthropic()\n\ndef repondre(q: str) -> str:\n' \
        '    return client.messages.create(model="claude-haiku-5-5", max_tokens=200, messages=[{"role": "user", "content": q}]).content[0].text\n'
TEST_PY = "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"
SERVEUR_JS = "import { createServer } from 'node:http';\ncreateServer((req, res) => res.end('ok')).listen(3000);\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.racine = Path(tempfile.mkdtemp(prefix="sendo-init-")) / "projet"
        self.racine.mkdir()

    def tearDown(self):
        shutil.rmtree(self.racine.parent, ignore_errors=True)

    def ecrire(self, fichiers: dict[str, str]) -> None:
        demo.ecrire(self.racine, fichiers)

    def lancer(self, *args):
        sortie, erreurs = io.StringIO(), io.StringIO()
        with redirect_stdout(sortie), redirect_stderr(erreurs):
            code = cli.main(list(args))
        return code, sortie.getvalue(), erreurs.getvalue()

    def chemins(self, plan):
        return [a.chemin for a in plan.ajouts]


class TestDeviner(Base):
    def test_types_devines(self):
        self.ecrire({"agent.py": AGENT})
        self.assertEqual(demarrage.plan(self.racine)[1].type, "agent")

    def test_base_importee_et_simple_mention(self):
        self.ecrire({"notes.py": '"""Comparer Supabase, sqlite3 et redis plus tard."""\nPRIX = 3\n'})
        self.assertEqual(demarrage.plan(self.racine)[1].type, "prototype", "un mot dans une chaîne n'est pas une base de données")
        self.ecrire({"db.mjs": "import { DatabaseSync } from 'node:sqlite';\nexport const db = new DatabaseSync('a.db');\n"})
        devine = demarrage.plan(self.racine)[1]
        self.assertEqual((devine.type, devine.raison), ("saas", "base de données dans db.mjs"))

    def test_serveur_bibliotheque_standard_et_vitrine(self):
        self.ecrire({"index.html": "<h1>Menuiserie</h1>\n"})
        self.assertEqual(demarrage.plan(self.racine)[1].type, "vitrine")
        self.ecrire({"app.py": "from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler\n"
                               "ThreadingHTTPServer(('127.0.0.1', 8000), BaseHTTPRequestHandler).serve_forever()\n"})
        self.assertEqual(demarrage.plan(self.racine)[1].type, "saas")


class TestPlan(Base):
    def test_agent_python(self):
        self.ecrire({"agent.py": AGENT, "tests/test_agent.py": TEST_PY, "requirements.txt": "anthropic\npytest\n"})
        plan, _ = demarrage.plan(self.racine)
        self.assertEqual(self.chemins(plan), [".sendo.json", "evals/LISEZMOI.md", ".github/workflows/tests.yml", "CLAUDE.md"])
        flux = plan.ajouts[2].contenu
        self.assertIn("python-version: '3.11'", flux)
        self.assertIn("pip install -r requirements.txt", flux)
        self.assertNotIn("pip install pytest", flux, "pytest est déjà dans requirements.txt")
        self.assertIn("python -m pytest", flux)
        self.assertIn("pull_request:", flux)
        self.assertEqual(json.loads(plan.ajouts[0].contenu), {"type": "agent", "echec_sur": "elevee", "seuils": {}})
        self.assertIn("sendo evals", plan.ajouts[3].contenu)

    def test_javascript_avec_verrou(self):
        self.ecrire({"package.json": json.dumps({"name": "x", "scripts": {"test": "node --test"}}), "package-lock.json": "{}",
                     "server.mjs": SERVEUR_JS, "tests/a.test.mjs": "import test from 'node:test';\ntest('ok', () => {});\n"})
        plan, devine = demarrage.plan(self.racine)
        self.assertEqual(devine.type, "saas")
        flux = next(a.contenu for a in plan.ajouts if a.chemin.endswith("tests.yml"))
        self.assertIn("run: npm ci", flux)
        self.assertIn("run: npm test", flux)
        self.assertIn("sendo charge", next(a.contenu for a in plan.ajouts if a.chemin == "CLAUDE.md"))

    def test_sans_tests_ni_workflow_existant(self):
        self.ecrire({"outil.py": "PRIX = 3\n"})
        plan, _ = demarrage.plan(self.racine)
        self.assertNotIn(".github/workflows/tests.yml", self.chemins(plan))
        self.assertTrue(any("aucun test trouvé" in r for r in plan.remarques))
        self.ecrire({"tests/test_a.py": TEST_PY, ".github/workflows/ci.yml": "on: [push]\njobs:\n  a:\n    steps:\n      - run: echo ok\n"})
        plan, _ = demarrage.plan(self.racine)
        self.assertNotIn(".github/workflows/tests.yml", self.chemins(plan))
        self.assertTrue(any("ne lance pas les tests" in r for r in plan.remarques))

    def test_reglages_existants_sans_type(self):
        self.ecrire({".sendo.json": '{"seuils": {"couverture": 70}}\n', "agent.py": AGENT})
        plan, _ = demarrage.plan(self.racine)
        self.assertTrue(any('ajouter à la main « "type": "agent" »' in r for r in plan.remarques))


class TestCommande(Base):
    def test_montre_puis_applique_sans_ecraser(self):
        self.ecrire({"agent.py": AGENT, "tests/test_agent.py": TEST_PY, "CLAUDE.md": "# Projet\nMes règles\n"})
        avant = sorted(p.relative_to(self.racine).as_posix() for p in self.racine.rglob("*"))
        code, sortie, _ = self.lancer("init", str(self.racine))
        self.assertEqual(code, 0)
        self.assertIn("type agent, deviné", sortie)
        self.assertIn("Rien n'est écrit", sortie)
        self.assertEqual(sorted(p.relative_to(self.racine).as_posix() for p in self.racine.rglob("*")), avant)
        code, sortie, _ = self.lancer("init", str(self.racine), "--type", "prototype", "--appliquer")
        self.assertEqual(code, 0)
        self.assertIn("type prototype, choisi (deviné : agent", sortie)
        self.assertIn("Première mesure : Sendo ·", sortie)
        self.assertEqual(json.loads((self.racine / ".sendo.json").read_text(encoding="utf-8"))["type"], "prototype")
        self.assertTrue((self.racine / ".github/workflows/tests.yml").is_file())
        self.assertTrue((self.racine / "CLAUDE.md").read_text(encoding="utf-8").startswith("# Projet\nMes règles\n\n## Sendo"))
        self.assertTrue((self.racine / ".sendo" / "historique.jsonl").is_file())
        code, sortie, _ = self.lancer("init", str(self.racine), "--type", "prototype")
        self.assertIn("Rien à créer", sortie)


class TestTypes(Base):
    def verifier(self):
        return verifier(self.racine, reglages=Reglages.charger(self.racine, SENDO))

    def test_agent_sans_questions_de_reference(self):
        self.ecrire({"agent.py": AGENT, ".sendo.json": '{"type": "agent"}'})
        v = self.verifier()
        s12 = [c for c in v.resultat.ouverts if c.regle == "S12"]
        self.assertEqual(len(s12), 1)
        self.assertIn("type « agent » sans questions de référence", s12[0].message)
        self.ecrire({".sendo.json": '{"type": "saas"}'})
        v = self.verifier()
        self.assertFalse([c for c in v.resultat.ouverts if c.regle == "S12"])
        self.assertTrue(any(a.startswith("S12 non mesurée") for a in v.resultat.avertissements))

    def test_charge_attendue_selon_le_type(self):
        self.ecrire({"server.mjs": SERVEUR_JS, ".sendo.json": '{"type": "vitrine"}'})
        self.assertFalse(any(a.startswith("C09") for a in self.verifier().resultat.avertissements))
        self.ecrire({".sendo.json": '{"type": "saas"}'})
        self.assertTrue(any(a.startswith("C09 non mesurée") for a in self.verifier().resultat.avertissements))

    def test_code_de_sortie_du_prototype(self):
        self.ecrire({"outil.py": "PRIX = 3\n", ".sendo.json": '{"type": "prototype"}'})
        code, sortie, _ = self.lancer("verifie", str(self.racine), "--sans-ecriture")
        self.assertIn("ELEVEE S01", sortie)
        self.assertEqual(code, 0, "un prototype ne bloque que sur un problème critique")
        self.ecrire({".sendo.json": '{"type": "saas"}'})
        self.assertEqual(self.lancer("verifie", str(self.racine), "--sans-ecriture")[0], 1)


if __name__ == "__main__":
    unittest.main()
