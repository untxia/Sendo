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

from sendo import cli, code, couts, demo, doublons, imports, rapport, sql
from sendo.adaptateurs import js, python
from sendo.adaptateurs.base import ResultatTests
from sendo.mesures import Options, compter_any, est_source, est_test, fonctions_publiques_python, lire_tsconfig
from sendo.regles import CATALOGUE, PAR_ID, SENDO
from sendo.regles import _exemples as _ex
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

    def test_phases_1_a_5_actives(self):
        self.assertEqual([r.id for r in SENDO.regles_actives()], [r.id for r in CATALOGUE])
        phases = {"S12": 4, "C09": 4}
        for r in SENDO.regles_actives():
            self.assertTrue(r.exemple_vulnerable and r.exemple_sain, r.id)
            self.assertEqual(r.portee, "projet")
            attendue = phases.get(r.id) or (1 if r.id in {"S01", "S02", "S03", "S04", "S05"} else (3 if r.id[0] == "C" else 2))
            self.assertEqual(r.phase, attendue, r.id)

    def test_profil(self):
        self.assertEqual((SENDO.fichier_reglages, SENDO.dossier, SENDO.objectif), (".sendo.json", ".sendo", 80))
        self.assertTrue(SENDO.ignore_en_ligne.search("x = 1  # sendo: ignore[S05] code généré"))
        self.assertIsNone(SENDO.ignore_en_ligne.search("x = 1  # ikerle: ignore[S05] autre outil"))


class TestExemples(Base):
    """Chaque vérification trouve son projet fragile et se tait sur le projet sain (la démo), puis S01 à S05 avec unittest."""

    def verifier_exemples(self, options_fabrique, regles):
        for regle in regles:
            with self.subTest(regle=regle.id):
                fragile = self.ecrire(regle.exemple_vulnerable, self.dossier / "fragile" / regle.id)
                sain = self.ecrire(regle.exemple_sain, self.dossier / "sain" / regle.id)
                v = verifier(fragile, options=options_fabrique())
                self.assertIn(regle.id, self.ids(v), rapport.court(v))
                v = verifier(sain, options=options_fabrique())
                self.assertEqual(self.ids(v), [], rapport.court(v))

    def test_avec_unittest_et_couverture_de_secours(self):
        regles = [r for r in SENDO.regles_actives() if r.phase == 1]
        self.verifier_exemples(lambda: Options(force_lanceur_python="unittest", force_couverture="sendo"), regles)

    def test_demo_franchit_la_porte(self):
        bilan = demo.lancer()
        self.assertTrue(bilan.porte_franchie, (bilan.manquees, bilan.fausses_alertes))
        self.assertTrue(bilan.evals_jugees and bilan.charge_testee)
        self.assertIn("ni localhost", bilan.charge_refusee)
        self.assertEqual(sorted(bilan.fragiles), sorted(r.id for r in SENDO.regles_actives()))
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
        projet.update({k: v for k, v in _ex.projet().items() if k in {"README.md", "CLAUDE.md", ".github/workflows/tests.yml"}})
        self.ecrire(projet)
        v = verifier(self.dossier)
        self.assertEqual(self.ids(v), [], rapport.court(v))
        self.assertEqual(round(rapport.taux_couverture(v)), 100)


class TestTsx(Base):
    """Projet TypeScript lancé par « tsx --test » (cas de Jakin) : jamais « node --test » à sa place."""

    PROJET = {
        "package.json": '{"name": "x", "type": "module", "scripts": {"test": "tsx --test test/*.test.ts"}}\n',
        "src/calcul.ts": "export function doubler(x: number): number {\n  return x * 2;\n}\n",
        # Import en « .js » d'un fichier « .ts » : seul tsx sait le résoudre, node --test échoue.
        "test/calcul.test.ts": (
            "import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { doubler } from '../src/calcul.js';\n\n"
            "test('doubler', () => {\n  assert.equal(doubler(2), 4);\n});\n"
        ),
    }

    def test_lanceur_reconnu(self):
        self.assertEqual(js.lanceur_js(self.dossier, json.loads(self.PROJET["package.json"]), True), "tsx --test")
        self.assertEqual(js.lanceur_js(self.dossier, {"scripts": {"test": "node --test"}}, True), "node --test")

    @unittest.skipUnless(NODE, "Node.js absent")
    def test_tsx_absent_non_mesure_sans_fausse_alerte(self):
        self.ecrire(self.PROJET)
        v = verifier(self.dossier)
        self.assertNotIn("S02", self.ids(v), rapport.court(v))
        self.assertIn("tsx", " ".join(v.resultat.avertissements))

    @unittest.skipUnless(NODE, "Node.js absent")
    def test_binaire_tsx_du_projet_utilise(self):
        temoin = Path(tempfile.mkdtemp(prefix="sendo-temoin-")) / "appele"
        self.addCleanup(shutil.rmtree, temoin.parent, ignore_errors=True)
        projet = {
            "package.json": '{"name": "x", "type": "module", "scripts": {"test": "tsx --test tests/*.test.mjs"}}\n',
            "src/calcul.mjs": TestNodeTest.PROJET["src/calcul.mjs"],
            "tests/calcul.test.mjs": TestNodeTest.PROJET["tests/calcul.test.mjs"],
            # Faux tsx : note son appel puis passe la main à node (mêmes options que le vrai).
            "node_modules/.bin/tsx": f'#!/bin/sh\necho appele > "{temoin}"\nexec node "$@"\n',
            "node_modules/.bin/tsx.cmd": f'@echo appele> "{temoin}"\r\n@node %*\r\n',
        }
        self.ecrire(projet)
        (self.dossier / "node_modules/.bin/tsx").chmod(0o755)
        v = verifier(self.dossier)
        self.assertTrue(temoin.is_file(), "le binaire tsx du projet n'a pas été lancé")
        s02 = next(c for c in v.resultat.ouverts if c.regle == "S02")
        self.assertIn("1 test sur 2", s02.message)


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
        regles = [r for r in SENDO.regles_actives() if r.phase == 1 or r.id in {"S09", "M10"}]
        for regle in regles:
            self.ecrire(regle.exemple_vulnerable, self.dossier / regle.id)
        avant = {p: p.read_bytes() for p in self.dossier.rglob("*") if p.is_file()}
        for regle in regles:
            verifier(self.dossier / regle.id)
        apres = {p: p.read_bytes() for p in self.dossier.rglob("*") if p.is_file()}
        self.assertEqual(avant, apres)


class TestCommandes(Base):
    def test_verifie_echec_sur_critique(self):
        self.ecrire(PAR_ID["S02"].exemple_vulnerable)
        code, sortie, _ = self.lancer("verifie", str(self.dossier), "--echec-sur", "critique")
        self.assertEqual(code, 1)
        self.assertTrue(sortie.startswith("Sendo · Solide 75/100 · Modifiable 100/100 · Scalable 100/100"), sortie)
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
        self.assertEqual(donnees["notes"], {"solide": 100, "modifiable": 100, "scalable": 100})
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
        self.assertIn("34 vérifications actives sur 34", sortie)
        code, _, erreurs = self.lancer("corrige")
        self.assertEqual(code, 2)
        self.assertIn("pas encore construite", erreurs)


class TestAnalyseDuCode(Base):
    """Mesures faites par Sendo lui-même (phase 2) et cas qui donnaient de fausses alertes."""

    def test_nettoyer_js_garde_les_lignes(self):
        texte = "const a = 'x // pas un commentaire'; // vrai\nconst r = /a{2}\\/b/g;\nconst t = `${a + '}'}`;\n"
        propre = code.nettoyer_js(texte)
        self.assertEqual(propre.count("\n"), texte.count("\n"))
        self.assertNotIn("commentaire", propre)
        self.assertNotIn("vrai", propre)
        self.assertIn("a +", propre)

    def test_complexite(self):
        py = "def f(a, b):\n    if a and b:\n        return 1\n    for x in a:\n        pass\n    def g():\n        if b:\n            pass\n    return 0\n"
        self.assertEqual({fn.nom: fn.complexite for fn in code.fonctions("a.py", py)}, {"f": 5, "g": 2})  # comme ruff C901
        js_ = "function f(a) {\n  if (a) { const g = (x) => { if (x) {} if (x) {} }; }\n  return a && b;\n}\n"
        self.assertEqual({fn.nom: fn.complexite for fn in code.fonctions("a.js", js_)}, {"f": 3, "g": 3})

    def test_cycles_et_imports(self):
        self.assertEqual(imports.cycles({"a": ["b"], "b": ["c"], "c": ["a"], "d": ["a"]}), [["a", "b", "c"]])
        modules = {"pkg": "pkg/__init__.py", "pkg.a": "pkg/a.py", "pkg.b": "pkg/b.py"}
        texte = "from typing import TYPE_CHECKING\nfrom . import b\nif TYPE_CHECKING:\n    from .b import X\n"
        self.assertEqual(imports.imports_python("pkg/a.py", texte, modules), [("pkg/b.py", 2)])
        fichiers = {"src/a.ts", "src/b.ts"}
        self.assertEqual(imports.imports_js("src/a.ts", "import { x } from './b.js';\nimport type { Y } from './b';\n", fichiers), [("src/b.ts", 1)])

    def test_duplication(self):
        bloc = "".join(f"    valeur_{i} = calculer_quelque_chose(entree, {i}, parametre_long)\n" for i in range(7))
        dupliquees, total, exemples = doublons.duplication({"a.py": "def f():\n" + bloc, "b.py": "def g():\n" + bloc})
        self.assertEqual((dupliquees, len(exemples)), (7, 1))

    def test_appel_modele_cite_dans_une_chaine_n_est_pas_un_appel(self):
        """Un analyseur qui cite « messages.create » dans une expression régulière n'appelle pas de modèle (M09, S11)."""
        analyseur = 'import json, re\nMOTIF = re.compile(r"anthropic|messages\\.create\\(")\n\n\ndef lire(texte: str) -> dict:\n    """Lit."""\n    return json.loads(texte)\n'
        self.ecrire(_ex.projet({"a.py": analyseur, "b.py": analyseur.replace("lire", "relire"),
                                "main.py": "from a import lire\nfrom b import relire\n\nprint(lire, relire)\n"}))
        v = verifier(self.dossier)
        self.assertFalse({"M09", "S11"} & set(self.ids(v)), rapport.court(v))

    def test_appel_http_direct_a_ollama(self):
        source = ("export async function demander(q) {\n  const r = await fetch(new URL('/api/chat', URL_OLLAMA), "
                  "{ method: 'POST', signal: AbortSignal.timeout(30000), body: JSON.stringify({ model: 'qwen', q }) });\n"
                  "  const reponse = await r.json();\n  return JSON.parse(reponse.message.content);\n}\n")
        self.ecrire(_ex.projet({"src/ia.mjs": source, "src/main.mjs": "import { demander } from './ia.mjs';\nawait demander('x');\n"}))
        v = verifier(self.dossier)
        self.assertIn("S11", self.ids(v), rapport.court(v))
        self.assertNotIn("S06", self.ids(v))

    def test_s11_deja_signale_par_ikerle(self):
        self.ecrire(PAR_ID["S11"].exemple_vulnerable)
        (self.dossier / ".ikerle").mkdir()
        v = verifier(self.dossier)
        self.assertNotIn("S11", self.ids(v))
        self.assertIn("déjà dans le rapport d'Ikerle", " ".join(v.journal.notes))

    def test_complexite_javascript_jamais_elevee_seule(self):
        decisions = "".join(f"  if (x === {i}) {{ return {i}; }}\n" for i in range(25))
        self.ecrire(_ex.projet({"src/a.mjs": f"export function f(x) {{\n{decisions}  return 0;\n}}\n",
                                "src/main.mjs": "import { f } from './a.mjs';\nconsole.log(f(1));\n"}))
        m03 = [c for c in verifier(self.dossier).resultat.ouverts if c.regle == "M03"]
        self.assertEqual([c.gravite.name for c in m03], ["MOYENNE"])
        self.assertIn("mesure approchée", m03[0].message)

    def test_seuils_modifiables_reglables(self):
        self.ecrire(PAR_ID["M01"].exemple_vulnerable)
        self.ecrire({".sendo.json": json.dumps({"parties_critiques": ["calcul.py"], "seuils": {"fonction_max_lignes": 80}})})
        self.assertNotIn("M01", self.ids(verifier(self.dossier)))


class TestScalable(Base):
    """Phase 3 : index manquants prouvés par le plan SQLite, coût par requête, et cas sans fausse alerte."""

    SQLITE = {"depot.py": '"""Dépôt."""\n\nimport sqlite3\n\nSCHEMA = """CREATE TABLE IF NOT EXISTS clients (id INTEGER PRIMARY KEY, nom TEXT);\n'
              'CREATE TABLE IF NOT EXISTS commandes (id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES clients(id),\n'
              '  statut TEXT CHECK (statut IN (\'ouverte\', \'close\')), reference TEXT);"""\n\n\n'
              'def commandes(base: sqlite3.Connection, client: int, statut: str) -> list[tuple[str]]:\n'
              '    """Commandes d\'un client."""\n'
              '    return base.execute("SELECT reference FROM commandes WHERE client_id = ? AND statut = ? LIMIT 50", (client, statut)).fetchall()\n'}

    def test_index_manquant_prouve_par_le_plan(self):
        v = verifier(self.ecrire(_ex.projet(self.SQLITE)))
        c02 = [c for c in v.resultat.ouverts if c.regle == "C02"]
        self.assertEqual(len(c02), 1)
        self.assertIn("CREATE INDEX idx_commandes_client_id ON commandes (client_id);", c02[0].message)
        self.assertEqual(c02[0].confiance.value, "sûre")  # SQLite embarqué : le plan est celui de la vraie base
        self.assertNotIn("statut", c02[0].message)  # liste fermée de valeurs : un index y sert peu

    def test_index_present_ou_requete_sans_filtre(self):
        tables = sql.lire_schema(["CREATE TABLE t (id INT PRIMARY KEY, a INT, b INT, UNIQUE(a, b)); CREATE INDEX t_b ON t (b);"])
        requetes = [sql.Requete("x.py", 1, sql.normaliser(q)) for q in ("SELECT * FROM t WHERE a = ?", "SELECT * FROM t WHERE b = $1", "SELECT * FROM t")]
        self.assertEqual(sql.index_manquants(requetes, tables), [])

    def test_schema_postgres_et_chaine_supabase(self):
        tables = sql.lire_schema([
            "create table public.profils (id uuid primary key default gen_random_uuid(), equipe_id uuid references public.equipes(id),"
            " email text not null unique, cree_le timestamptz default now());\n"
            "alter table public.profils add column if not exists ville text;\n"
            "create index concurrently if not exists profils_ville on public.profils using btree (ville);"])
        t = tables["profils"]
        self.assertEqual(t.colonnes, ["id", "equipe_id", "email", "cree_le", "ville"])
        self.assertEqual(t.indexees(), {"id", "email", "ville"})
        f = self.fichier("app.ts", "const { data } = await supabase.from('profils').select('*').eq('equipe_id', equipe);\n")
        requetes = sql.requetes(f)
        self.assertEqual(requetes[0].texte, "SELECT * FROM profils WHERE equipe_id = 1")
        self.assertEqual([(i.table, i.colonne) for i in sql.index_manquants(requetes, tables)], [("profils", "equipe_id")])

    def test_requete_en_boucle_sqlite_est_moyenne(self):
        code_js = ("import { DatabaseSync } from 'node:sqlite';\nconst db = new DatabaseSync(':memory:');\n"
                   "const lire = db.prepare('SELECT nom FROM clients WHERE id = ?');\n"
                   "export const noms = (ids) => ids.map((id) => lire.get(id).nom);\n")
        v = verifier(self.ecrire(_ex.projet({"noms.mjs": code_js})))
        c01 = [c for c in v.resultat.ouverts if c.regle == "C01"]
        self.assertEqual(len(c01), 1)
        self.assertEqual(c01[0].gravite.libelle, "moyenne")
        self.assertIn("lire.get()", c01[0].message)

    def test_etat_en_memoire_hors_serveur_ou_cache(self):
        hors_serveur = '"""Outil en ligne de commande."""\n\nvus: dict[str, int] = {}\n\n\ndef compter(mot: str) -> None:\n    """Compte."""\n    vus[mot] = vus.get(mot, 0) + 1\n'
        v = verifier(self.ecrire(_ex.projet({"outil.py": hors_serveur})))
        self.assertNotIn("C04", self.ids(v))
        cache_js = "import express from 'express';\nconst app = express();\nconst cacheRendus = new Map();\napp.get('/p', (req, res) => {\n  cacheRendus.set(req.path, 1);\n  res.end();\n});\n"
        v = verifier(self.ecrire(_ex.projet({"serveur.mjs": cache_js}), self.dossier / "js"))
        c04 = [c for c in v.resultat.ouverts if c.regle == "C04"]
        self.assertEqual([c.gravite.libelle for c in c04], ["moyenne"])

    def test_cout_par_requete(self):
        fichiers = _ex.projet({"agent.py": '"""Agent."""\n\nimport anthropic\n\nclient = anthropic.Anthropic()\nCONSIGNE = "' + "x" * 400 + '"\n\n\n'
                               'def repondre(question: str) -> str:\n    """Réponse."""\n'
                               '    rep = client.messages.create(model="claude-sonnet-5-5", max_tokens=1000, system=CONSIGNE,\n'
                               '                                 messages=[{"role": "user", "content": question}])\n'
                               '    return rep.content[0].text\n\n\nif __name__ == "__main__":\n    print(repondre("?"))\n'})
        v = verifier(self.ecrire(fichiers))
        self.assertEqual(len(v.couts), 1)
        c = v.couts[0]
        self.assertEqual((c.modele, c.fournisseur, c.entree_fixe, c.sortie_max, c.variable), ("claude-sonnet-5-5", "Anthropic", 100, 1000, True))
        self.assertAlmostEqual(c.cout_max, (100 * 2 + 1000 * 10) / 1_000_000)
        self.assertIn("Coût par requête", rapport.court(v))
        self.assertIn("≈ 0,0102 $ par requête hors contenu variable", rapport.court(v))
        self.assertEqual(rapport.en_json(v)["couts"][0]["cout_max_dollars"], 0.0102)
        self.assertIn("## Coût par requête", rapport.markdown(v))
        # Tarif négocié ou autre modèle : .sendo.json
        fichiers[".sendo.json"] = '{"parties_critiques": ["calcul.py"], "tarifs": {"claude-sonnet-5-5": [1, 5]}}\n'
        v = verifier(self.ecrire(fichiers))
        self.assertAlmostEqual(v.couts[0].cout_max, (100 * 1 + 1000 * 5) / 1_000_000)

    def test_ollama_local_gratuit_et_jamais_c07(self):
        js_ = ("const CONFIG = { modele: process.env.MODELE || 'qwen3:8b' };\n"
               "async function demander(texte) {\n  const r = await fetch('http://127.0.0.1:11434/api/chat', { method: 'POST', signal: AbortSignal.timeout(60000),\n"
               "    body: JSON.stringify({ model: CONFIG.modele, options: { num_ctx: 8192, num_predict: 512 },\n"
               "      messages: [{ role: 'user', content: texte }] }) });\n  return r.json();\n}\n"
               "export async function tout(textes) {\n  const sorties = [];\n  for (const t of textes) sorties.push(await demander(t));\n  return sorties;\n}\n")
        v = verifier(self.ecrire(_ex.projet({"ia.mjs": js_})))
        self.assertNotIn("C07", self.ids(v))
        c = v.couts[0]
        self.assertEqual((c.modele, c.local, c.plafond_entree, c.sortie_max, c.cout_max), ("qwen3:8b", True, 8192, 512, 0.0))
        self.assertIn("0 $ (modèle local)", c.en_mots())

    def test_tarifs_a_jour(self):
        self.assertEqual(couts.tarif("claude-opus-5-5"), (4.0, 20.0))
        self.assertEqual(couts.tarif("claude-haiku-4-5-20251001"), (1.0, 5.0))
        self.assertIsNone(couts.tarif("gpt-inconnu"))

    def fichier(self, chemin: str, texte: str):
        from ikerle.modeles import Fichier

        return Fichier(racine=self.dossier, chemin=chemin, texte=texte)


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
