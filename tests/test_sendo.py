"""Tests de Sendo : catalogue, exemples fragile et sain par vérification, adaptateurs, rapports et commandes."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sendo import cli, demo, rapport
from sendo.adaptateurs import js, python
from sendo.adaptateurs.base import ResultatTests
from sendo.mesures import Options, compter_any, est_source, est_test, fonctions_publiques_python, lire_tsconfig
from sendo.regles import CATALOGUE, PAR_ID, SENDO
from sendo.verification import verifier

RACINE_SENDO = Path(__file__).resolve().parent.parent
NODE = js.node_disponible()


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="sendo-test-"))

    def tearDown(self):
        shutil.rmtree(self.dossier, ignore_errors=True)

    def ecrire(self, fichiers: dict[str, str], dossier: Path | None = None) -> Path:
        dossier = dossier or self.dossier
        demo.ecrire(dossier, fichiers)
        return dossier

    def ids(self, v):
        return sorted({c.regle for c in v.resultat.ouverts})

    def lancer(self, *args):
        sortie, erreurs = io.StringIO(), io.StringIO()
        with redirect_stdout(sortie), redirect_stderr(erreurs):
            code = cli.main(list(args))
        return code, sortie.getvalue(), erreurs.getvalue()


class TestCatalogue(unittest.TestCase):
    def test_trente_quatre_verifications(self):
        self.assertEqual(len(CATALOGUE), 34)
        self.assertEqual(len(PAR_ID), 34)
        self.assertEqual({r.id[0] for r in CATALOGUE}, {"S", "M", "C"})
        self.assertEqual(sum(1 for r in CATALOGUE if r.id[0] == "S"), 12)
        self.assertEqual(sum(1 for r in CATALOGUE if r.id[0] == "M"), 12)
        self.assertEqual(sum(1 for r in CATALOGUE if r.id[0] == "C"), 10)

    def test_phase_1_active_s01_a_s05(self):
        self.assertEqual([r.id for r in SENDO.regles_actives()], ["S01", "S02", "S03", "S04", "S05"])
        for r in SENDO.regles_actives():
            self.assertTrue(r.exemple_vulnerable and r.exemple_sain, r.id)
            self.assertEqual(r.portee, "projet")

    def test_profil(self):
        self.assertEqual((SENDO.fichier_reglages, SENDO.dossier, SENDO.objectif), (".sendo.json", ".sendo", 80))
        self.assertTrue(SENDO.ignore_en_ligne.search("x = 1  # sendo: ignore[S05] code généré"))
        self.assertIsNone(SENDO.ignore_en_ligne.search("x = 1  # ikerle: ignore[S05] autre outil"))


class TestExemples(Base):
    """Chaque vérification trouve son projet fragile et se tait sur le projet sain, avec pytest et avec unittest."""

    def verifier_exemples(self, options_fabrique):
        for regle in SENDO.regles_actives():
            with self.subTest(regle=regle.id):
                fragile = self.ecrire(regle.exemple_vulnerable, self.dossier / "fragile" / regle.id)
                sain = self.ecrire(regle.exemple_sain, self.dossier / "sain" / regle.id)
                v = verifier(fragile, options=options_fabrique())
                self.assertIn(regle.id, self.ids(v), rapport.court(v))
                v = verifier(sain, options=options_fabrique())
                self.assertEqual(self.ids(v), [], rapport.court(v))

    def test_avec_le_lanceur_disponible(self):
        self.verifier_exemples(Options)

    def test_avec_unittest_et_couverture_de_secours(self):
        self.verifier_exemples(lambda: Options(force_lanceur_python="unittest", force_couverture="sendo"))

    def test_demo_franchit_la_porte(self):
        bilan = demo.lancer()
        self.assertTrue(bilan.porte_franchie, (bilan.manquees, bilan.fausses_alertes))
        self.assertFalse(bilan.dossier.exists())


class TestAdaptateursPython(unittest.TestCase):
    def test_lignes_executables_sans_docstring(self):
        texte = '"""Module."""\n\n\ndef f(x: int) -> int:\n    """Doc."""\n    return x\n'
        self.assertEqual(python.lignes_executables(texte), {4, 6})

    def test_linter_de_secours(self):
        texte = "import os\nimport sys\n\n\ndef f(x):\n    if x == None:\n        return sys.argv\n"
        codes = [(p.code, p.ligne) for p in python.linter_de_secours("a.py", texte)]
        self.assertEqual(codes, [("F401", 1), ("E711", 6)])
        self.assertEqual(python.linter_de_secours("b.py", "def f(:\n")[0].code, "syntaxe")
        self.assertEqual(python.linter_de_secours("pkg/__init__.py", "from .a import b\n"), [])
        self.assertEqual(python.linter_de_secours("c.py", "import os  # noqa: F401\n"), [])

    def test_fonctions_publiques(self):
        texte = (
            "def a(x: int) -> int: ...\n"
            "def b(x): ...\n"
            "def _privee(x): ...\n"
            "class C:\n"
            "    def m(self, y: str) -> None: ...\n"
            "    def n(self, *args, **kw) -> None: ...\n"
        )
        self.assertEqual(fonctions_publiques_python(texte), [("a", 1, True), ("b", 2, False), ("m", 5, True), ("n", 6, False)])


class TestAdaptateursJs(unittest.TestCase):
    def test_tsconfig_jsonc(self):
        texte = '{\n  // commentaire\n  "compilerOptions": { "strict": true, /* bloc */ "url": "http://x//y", },\n}\n'
        self.assertEqual(lire_tsconfig(texte), {"compilerOptions": {"strict": True, "url": "http://x//y"}})

    def test_compter_any(self):
        texte = "let a: any = 1;\nconst b = c as any; // any ici ne compte pas\nfunction f(x: string): void {}\nlet d: any[] = [];\n"
        self.assertEqual(compter_any(texte), [1, 2, 4])

    def test_lcov(self):
        racine = Path("/projet")
        texte = "TN:\nSF:/projet/src/a.mjs\nLF:10\nLH:7\nend_of_record\nSF:/ailleurs/b.mjs\nLF:3\nLH:3\nend_of_record\n"
        self.assertEqual(js.lire_lcov(racine, texte), {"src/a.mjs": (7, 10)})

    def test_tap(self):
        sortie = (
            "TAP version 13\n# Subtest: addition\nok 1 - addition\n"
            "# Subtest: suite\n    # Subtest: soustraction\n    not ok 1 - soustraction\n      ---\n"
            "      location: '/projet/tests/a.test.mjs:12:3'\n      failureType: 'testCodeFailure'\n"
            "      error: |-\n        Expected values to be strictly equal\n      ...\n"
            "not ok 2 - suite\n  ---\n  failureType: 'subtestsFailed'\n  ...\n# tests 2\n# pass 1\n# fail 1\n"
        )
        resultat = ResultatTests(lanceur="node --test")
        js._lire_tap(Path("/projet"), sortie, resultat)
        self.assertEqual(resultat.total, 2)
        self.assertEqual([(e.nom, e.chemin, e.ligne) for e in resultat.echecs], [("soustraction", "tests/a.test.mjs", 12)])
        self.assertIn("strictly equal", resultat.echecs[0].message)

    def test_reconnaissance_des_fichiers(self):
        self.assertTrue(est_test("tests/a.test.mjs") and est_test("src/__tests__/b.ts") and est_test("test_x.py"))
        self.assertTrue(est_source("src/a.mjs") and est_source("app/main.py"))
        self.assertFalse(est_source("vite.config.ts") or est_source("types/index.d.ts") or est_source("tests/aide.mjs"))


@unittest.skipUnless(NODE, "Node.js absent")
class TestNodeTest(Base):
    PROJET = {
        "package.json": '{"name": "x", "type": "module", "scripts": {"test": "node --test"}}\n',
        "src/calcul.mjs": "export function doubler(x) {\n  return x * 2;\n}\n\nexport function inutile(x) {\n  if (x) {\n    return 1;\n  }\n  return 2;\n}\n",
        "tests/calcul.test.mjs": (
            "import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { doubler } from '../src/calcul.mjs';\n\n"
            "test('doubler', () => {\n  assert.equal(doubler(2), 4);\n});\n\ntest('doubler faux', () => {\n  assert.equal(doubler(2), 5);\n});\n"
        ),
    }

    def test_echec_couverture_et_syntaxe(self):
        self.ecrire(self.PROJET)
        self.ecrire({"src/casse.mjs": "export function ( {\n"})
        v = verifier(self.dossier)
        self.assertIn("S02", self.ids(v), rapport.court(v))
        s02 = next(c for c in v.resultat.ouverts if c.regle == "S02")
        self.assertEqual((s02.chemin, s02.ligne), ("tests/calcul.test.mjs", 9))
        self.assertIn("1 test sur 2", s02.message)
        self.assertIsNotNone(rapport.taux_couverture(v))
        s05 = next(c for c in v.resultat.ouverts if c.regle == "S05")
        self.assertEqual(s05.chemin, "src/casse.mjs")
        textes = " ".join(v.resultat.avertissements)
        self.assertIn("S05 partielle", textes)
        self.assertIn("checkJs", textes)

    def test_projet_sain(self):
        projet = dict(self.PROJET)
        projet["tests/calcul.test.mjs"] = projet["tests/calcul.test.mjs"].replace("doubler(2), 5", "doubler(3), 6")
        projet["src/calcul.mjs"] = "export function doubler(x) {\n  return x * 2;\n}\n"
        self.ecrire(projet)
        v = verifier(self.dossier)
        self.assertEqual(self.ids(v), [], rapport.court(v))
        self.assertEqual(round(rapport.taux_couverture(v)), 100)


class TestReglagesEtIgnores(Base):
    def test_seuil_de_couverture_reglable(self):
        self.ecrire(PAR_ID["S03"].exemple_vulnerable)
        self.ecrire({".sendo.json": json.dumps({"seuils": {"couverture": 20}})})
        self.assertNotIn("S03", self.ids(verifier(self.dossier)))

    def test_parties_critiques(self):
        self.ecrire(PAR_ID["S03"].exemple_vulnerable)
        self.ecrire({"coeur.py": 'def un() -> int:\n    """Un."""\n    return 1\n',
                     "tests/test_coeur.py": "import unittest\n\nfrom coeur import un\n\n\nclass T(unittest.TestCase):\n"
                                         "    def test_un(self) -> None:\n        self.assertEqual(un(), 1)\n",
                     ".sendo.json": json.dumps({"parties_critiques": ["coeur.py"]})})
        self.assertNotIn("S03", self.ids(verifier(self.dossier)))

    def test_ignore_en_ligne_avec_raison(self):
        exemple = dict(PAR_ID["S05"].exemple_vulnerable)
        exemple["calcul.py"] = exemple["calcul.py"].replace("import os\n", "import os  # sendo: ignore[S05] import gardé pour la phase 2\n")
        self.ecrire(exemple)
        v = verifier(self.dossier)
        self.assertNotIn("S05", self.ids(v))
        self.assertEqual([c.regle for c in v.resultat.ignores], ["S05"])


class TestProjetIntact(Base):
    def test_verifier_ne_modifie_pas_le_projet(self):
        for regle in SENDO.regles_actives():
            self.ecrire(regle.exemple_vulnerable, self.dossier / regle.id)
        avant = {p: p.read_bytes() for p in self.dossier.rglob("*") if p.is_file()}
        for regle in SENDO.regles_actives():
            verifier(self.dossier / regle.id)
        apres = {p: p.read_bytes() for p in self.dossier.rglob("*") if p.is_file()}
        self.assertEqual(avant, apres)


class TestCommandes(Base):
    def test_verifie_echec_sur_critique(self):
        self.ecrire(PAR_ID["S02"].exemple_vulnerable)
        code, sortie, _ = self.lancer("verifie", str(self.dossier), "--echec-sur", "critique")
        self.assertEqual(code, 1)
        self.assertTrue(sortie.startswith("Sendo · Solide 75/100 · Modifiable : phase 2 · Scalable : phase 3"), sortie)
        self.assertIn("CRITIQUE S02", sortie)
        self.assertEqual((self.dossier / ".sendo" / ".gitignore").read_text(encoding="utf-8").splitlines()[-1], "*")
        historique = (self.dossier / ".sendo" / "historique.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(historique[-1])["solide"], 75)

    def test_verifie_sain_code_zero_et_json(self):
        self.ecrire(PAR_ID["S02"].exemple_sain)
        code, sortie, _ = self.lancer("verifie", str(self.dossier), "--format", "json", "--sans-ecriture")
        self.assertEqual(code, 0)
        donnees = json.loads(sortie)
        self.assertEqual((donnees["outil"], donnees["score"], donnees["objectif"]), ("sendo", 100, 80))
        self.assertEqual(donnees["notes"], {"solide": 100, "modifiable": None, "scalable": None})
        self.assertEqual(donnees["couverture"], 100.0)
        self.assertFalse((self.dossier / ".sendo").exists())

    def test_markdown(self):
        self.ecrire(PAR_ID["S04"].exemple_vulnerable)
        code, sortie, _ = self.lancer("verifie", str(self.dossier), "--format", "markdown", "--sans-ecriture")
        self.assertIn("# Rapport Sendo", sortie)
        self.assertIn("| Solide | 92/100 |", sortie)
        self.assertIn("Problèmes ouverts", sortie)

    def test_changed_sans_tests(self):
        self.ecrire(PAR_ID["S02"].exemple_vulnerable)
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "init", "-q"], cwd=self.dossier, check=True)
        subprocess.run([*git, "add", "."], cwd=self.dossier, check=True)
        subprocess.run([*git, "commit", "-q", "-m", "init"], cwd=self.dossier, check=True)
        self.ecrire({"nouveau.py": "import os\n"})
        v = verifier(self.dossier, changed=True)
        self.assertEqual(self.ids(v), ["S05"])
        self.assertTrue(all(c.chemin == "nouveau.py" for c in v.resultat.ouverts))
        self.assertIn("tests et couverture non relancés", " ".join(v.journal.notes))

    def test_regles_et_commande_prevue(self):
        code, sortie, _ = self.lancer("regles", "--toutes")
        self.assertEqual(code, 0)
        self.assertIn("5 vérifications actives sur 34", sortie)
        code, _, erreurs = self.lancer("charge", "--url", "http://localhost:3000")
        self.assertEqual(code, 2)
        self.assertIn("phase 4", erreurs)


class TestDepot(unittest.TestCase):
    def test_aucun_caractere_invisible_dans_le_depot(self):
        invisibles = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u202e"}
        for chemin in RACINE_SENDO.rglob("*"):
            if chemin.is_file() and ".git" not in chemin.parts and chemin.suffix in {".py", ".md", ".toml", ".json"}:
                texte = chemin.read_text(encoding="utf-8")
                self.assertFalse(invisibles & set(texte), chemin)

    def test_bibliotheque_standard_seulement(self):
        import ast
        import sys

        permis = set(sys.stdlib_module_names) | {"ikerle", "sendo"}
        for chemin in (RACINE_SENDO / "sendo").rglob("*.py"):
            for noeud in ast.walk(ast.parse(chemin.read_text(encoding="utf-8"))):
                if isinstance(noeud, ast.Import):
                    noms = [a.name.split(".")[0] for a in noeud.names]
                elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
                    noms = [noeud.module.split(".")[0]]
                else:
                    continue
                for nom in noms:
                    self.assertIn(nom, permis, f"{chemin.name} importe {nom}")


if __name__ == "__main__":
    unittest.main()
