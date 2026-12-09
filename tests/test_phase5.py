"""Phase 5 : évolution des notes dans le temps (sendo dette) et rapport relu par les agents de Buruzagi."""

from __future__ import annotations

import datetime as dt
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sendo import cli, dette, rapport

MAINTENANT = dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc)


def ligne(date: str, solide=90, modifiable=90, scalable=90, elevees=0, **autres) -> dict:
    return {"date": date, "note": min(n for n in (solide, modifiable, scalable) if n is not None) if any((solide, modifiable, scalable)) else None,
            "solide": solide, "modifiable": modifiable, "scalable": scalable,
            "critique": 0, "élevée": elevees, "moyenne": 0, "faible": 0, "tokens": 0, **autres}


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="sendo-dette-"))

    def tearDown(self):
        shutil.rmtree(self.dossier, ignore_errors=True)

    def historique(self, lignes, projet: str = "projet", outil: str = ".sendo", brut: str = "") -> Path:
        racine = self.dossier / projet
        (racine / outil).mkdir(parents=True, exist_ok=True)
        texte = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lignes) + brut
        (racine / outil / "historique.jsonl").write_text(texte, encoding="utf-8")
        return racine

    def lancer(self, *args):
        sortie, erreurs = io.StringIO(), io.StringIO()
        with redirect_stdout(sortie), redirect_stderr(erreurs):
            code = cli.main(list(args))
        return code, sortie.getvalue(), erreurs.getvalue()


class TestTendance(Base):
    def test_baisse_d_un_mois_a_l_autre(self):
        racine = self.historique([ligne("2026-11-03T10:00:00+00:00", modifiable=70),
                                  ligne("2026-11-28T10:00:00+00:00", modifiable=95),
                                  ligne("2026-12-02T10:00:00+00:00", modifiable=82, elevees=2)])
        t = dette.tendance(racine, maintenant=MAINTENANT)
        self.assertEqual([m.mois for m in dette.par_mois(t.mesures)], ["2026-11", "2026-12"])
        self.assertEqual(t.reference.notes["modifiable"], 95, "la référence est la dernière mesure du mois précédent")
        self.assertEqual(t.sens, "se dégrade")
        self.assertEqual(t.ecarts["modifiable"], -13)
        self.assertTrue(any("Modifiable baisse de 13 points depuis 2026-11 (95 → 82)" in a for a in t.baisses))
        self.assertTrue(any("2 problèmes critiques ou élevés de plus" in a for a in t.baisses))
        texte = dette.en_texte(t)
        self.assertIn("! Modifiable baisse de 13 points", texte)
        self.assertIn("modifiable −13", texte)

    def test_petite_baisse_et_progression(self):
        petite = self.historique([ligne("2026-11-28T10:00:00+00:00", solide=90), ligne("2026-12-02T10:00:00+00:00", solide=87)], "petite")
        self.assertEqual(dette.tendance(petite, maintenant=MAINTENANT).sens, "stable")
        stricte = dette.tendance(petite, {"seuils": {"dette_baisse": 2}}, maintenant=MAINTENANT)
        self.assertEqual(stricte.sens, "se dégrade", "seuil dette_baisse de .sendo.json")
        mieux = self.historique([ligne("2026-11-28T10:00:00+00:00", solide=80), ligne("2026-12-02T10:00:00+00:00", solide=88)], "mieux")
        self.assertEqual(dette.tendance(mieux, maintenant=MAINTENANT).sens, "progresse")

    def test_meme_mois_et_premiere_mesure(self):
        seule = self.historique([ligne("2026-12-02T10:00:00+00:00")], "seule")
        t = dette.tendance(seule, maintenant=MAINTENANT)
        self.assertEqual(t.sens, "première mesure")
        self.assertIsNone(t.reference)
        deux = self.historique([ligne("2026-12-01T10:00:00+00:00", scalable=95), ligne("2026-12-02T10:00:00+00:00", scalable=80)], "deux")
        t = dette.tendance(deux, maintenant=MAINTENANT)
        self.assertIn("la mesure du 01/12", t.depuis)
        self.assertEqual(t.sens, "se dégrade")

    def test_note_qui_n_est_plus_mesuree(self):
        racine = self.historique([ligne("2026-11-28T10:00:00+00:00"), ligne("2026-12-02T10:00:00+00:00", solide=None)])
        t = dette.tendance(racine, maintenant=MAINTENANT)
        self.assertTrue(any("Solide n'est plus mesurée" in a for a in t.baisses), "un outil absent ne doit pas passer inaperçu")

    def test_remarques_objectif_anciennete_lignes_abimees(self):
        racine = self.historique([ligne("2026-10-01T10:00:00+00:00", scalable=72)], brut="pas du json\n{\"sans\": \"date\"}\n")
        t = dette.tendance(racine, maintenant=MAINTENANT)
        self.assertEqual(t.abimees, 2)
        remarques = " ".join(t.remarques)
        self.assertIn("Scalable 72 sous l'objectif de mise en ligne (80)", remarques)
        self.assertIn("il y a 68 jours", remarques)
        self.assertIn("2 lignes illisibles", remarques)

    def test_note_de_securite_d_ikerle(self):
        racine = self.historique([ligne("2026-11-28T10:00:00+00:00"), ligne("2026-12-02T10:00:00+00:00")])
        self.historique([{"date": "2026-11-20T10:00:00+00:00", "score": 96}, {"date": "2026-12-01T10:00:00+00:00", "score": 84}],
                        outil=".ikerle")
        t = dette.tendance(racine, maintenant=MAINTENANT)
        self.assertEqual(t.derniere.notes["securite"], 84)
        self.assertEqual(t.derniere.globale, 90, "la sécurité reste la note d'Ikerle : elle ne change pas la note de Sendo")
        self.assertTrue(any("Sécurité baisse de 12 points" in a for a in t.baisses))
        self.assertIn("Sécurité", dette.en_texte(t))


class TestCommande(Base):
    def test_dette_bilan_et_codes_de_sortie(self):
        self.historique([ligne("2026-11-28T10:00:00+00:00", modifiable=95), ligne("2026-12-02T10:00:00+00:00", modifiable=80)], "a")
        self.historique([ligne("2026-12-02T10:00:00+00:00")], "groupe/b")
        (self.dossier / "node_modules" / "x" / ".sendo").mkdir(parents=True)
        self.assertEqual(len(dette.trouver_projets(self.dossier)), 2)
        code, sortie, _ = self.lancer("dette", str(self.dossier))
        self.assertEqual(code, 0)
        self.assertIn("bilan de 2 projets", sortie)
        self.assertIn("! a : Modifiable baisse de 15 points", sortie)
        code, _, _ = self.lancer("dette", str(self.dossier), "--echec-si-baisse")
        self.assertEqual(code, 1)
        code, sortie, _ = self.lancer("dette", str(self.dossier / "a"), "--format", "json")
        donnees = json.loads(sortie)
        self.assertEqual(donnees[0]["sens"], "se dégrade")
        self.assertEqual(donnees[0]["ecarts"]["modifiable"], -15)

    def test_dette_sans_mesure(self):
        (self.dossier / "vide").mkdir()
        code, sortie, _ = self.lancer("dette", str(self.dossier / "vide"))
        self.assertEqual(code, 2)
        self.assertIn("lancer sendo verifie", sortie)

    def test_verifie_enregistre_la_tendance_et_rapport_dernier(self):
        racine = self.dossier / "petit"
        racine.mkdir()
        (racine / "outil.py").write_text("def double(x: int) -> int:\n    return 2 * x\n", encoding="utf-8")
        code, _, erreurs = self.lancer("rapport", str(racine), "--dernier")
        self.assertEqual(code, 2)
        self.assertIn("lancer d'abord sendo verifie", erreurs)
        self.lancer("verifie", str(racine))
        self.lancer("verifie", str(racine))
        donnees = json.loads((racine / ".sendo" / "dernier-rapport.json").read_text(encoding="utf-8"))
        self.assertEqual(donnees["tendance"]["mesures"], 2)
        self.assertEqual(donnees["tendance"]["sens"], "stable")
        code, sortie, _ = self.lancer("rapport", str(racine), "--dernier")
        self.assertEqual(code, 0)
        premiere = sortie.splitlines()[0]
        self.assertIn("rapport enregistré, rien relancé", premiere)
        self.assertIn("Tendance : stable", sortie)
        self.assertIn("S01", sortie, "le projet sans tests garde son constat dans le rapport relu")


class TestRapportRelu(unittest.TestCase):
    def test_court_depuis_json(self):
        donnees = {"date": "2026-12-09T10:00:00+00:00", "notes": {"solide": 80, "modifiable": None, "scalable": 90},
                   "compte": {"critique": 0, "élevée": 1, "moyenne": 2, "faible": 0},
                   "failles": [{"regle": "S02", "gravite": "élevée", "confiance": "sûre", "fichier": "a.py", "ligne": 3,
                                "message": "2 tests en échec", "correctif": "corriger", "ignoree": False},
                               {"regle": "M02", "gravite": "moyenne", "confiance": "à vérifier", "fichier": "b.py", "ligne": 1,
                                "message": "fichier long", "correctif": "découper", "ignoree": False},
                               {"regle": "M05", "gravite": "moyenne", "confiance": "faux positif", "fichier": "c.py", "ligne": 1,
                                "message": "écarté", "correctif": "", "ignoree": False},
                               {"regle": "M07", "gravite": "moyenne", "confiance": "sûre", "fichier": "d.py", "ligne": 1,
                                "message": "ignoré", "correctif": "", "ignoree": True}],
                   "non_mesure": [{"verification": "S03", "outil": "coverage.py", "raison": "absent"}]}
        texte = rapport.court_depuis_json(donnees)
        self.assertIn("Modifiable non mesurée", texte)
        self.assertIn("3 problèmes (1 élevée, 2 moyennes)", texte)
        self.assertIn("ELEVEE S02 a.py:3 2 tests en échec → corriger", texte)
        self.assertIn("MOYENNE M02 b.py:1 fichier long → découper [à vérifier]", texte)
        self.assertNotIn("M05", texte)
        self.assertNotIn("M07", texte)
        self.assertIn("~ non mesuré : S03 (coverage.py) absent", texte)


if __name__ == "__main__":
    unittest.main()
