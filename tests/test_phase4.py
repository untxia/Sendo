"""Phase 4 : questions de référence des agents (S12), test de charge (C09) et revue IA économe."""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from ikerle.faux_ollama import FauxOllama
from ikerle.triage_ia import TriageIA

from sendo import charge, cli, demo, evals, rapport
from sendo.juges import juger, valider_schema
from sendo.regles import PAR_ID, SENDO
from sendo.regles import rejeux
from sendo.revue import revoir
from sendo.verification import verifier

AGENT = '''import json
import sys

demande = json.load(sys.stdin)
q = demande["question"]
if "outil" in q:
    print(json.dumps({"reponse": "Je cherche.", "outils": [{"nom": "rechercher", "parametres": {"q": "carrelage Bayonne"}}], "jetons": 900}))
elif "plante" in q:
    sys.exit(3)
else:
    print(json.dumps({"reponse": {"prix": 42, "unite": "m²"}, "jetons": 120}))
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="sendo-p4-"))

    def tearDown(self):
        shutil.rmtree(self.dossier, ignore_errors=True)

    def ecrire(self, fichiers: dict, dossier: Path | None = None) -> Path:
        dossier = dossier or self.dossier
        demo.ecrire(dossier, fichiers)
        return dossier

    def lancer(self, *args):
        sortie, erreurs = io.StringIO(), io.StringIO()
        with redirect_stdout(sortie), redirect_stderr(erreurs):
            code = cli.main(list(args))
        return code, sortie.getvalue(), erreurs.getvalue()

    def q(self, **d):
        d.setdefault("question", "Q ?")
        return evals.Question(id=d.get("id", "q"), question=d["question"], donnees=d)


class TestJuges(Base):
    def test_schema(self):
        schema = {"type": "object", "required": ["prix"], "properties": {"prix": {"type": "integer", "minimum": 0},
                                                                          "unite": {"enum": ["m²", "ml"]}}}
        self.assertEqual(valider_schema({"prix": 3, "unite": "m²"}, schema), [])
        self.assertEqual(len(valider_schema({"prix": -1, "unite": "kg"}, schema)), 2)
        self.assertEqual(valider_schema({"unite": "m²"}, schema), ["$.prix manquant"])
        self.assertEqual(valider_schema([1, 2, 3], {"type": "array", "maxItems": 2}), ["$ a plus de 2 éléments"])
        self.assertEqual(valider_schema(True, {"type": "integer"}), ["$ devrait être integer"])

    def test_contenu_outil_refus_plafonds(self):
        r = evals.lire_reponse({"reponse": "Comptez 35 € le m², source : FFB.", "jetons": 500, "outils": [{"nom": "rechercher", "parametres": {"q": "Carrelage"}}]})
        self.assertTrue(juger(self.q(contient=["re:\\d+ €", "m²"], interdit=["http"]), r).reussi)
        self.assertFalse(juger(self.q(contient=["euros"]), r).reussi)
        self.assertTrue(juger(self.q(outil={"nom": "rechercher", "parametres": {"q": "carrelage"}}), r).reussi)
        self.assertFalse(juger(self.q(outil={"nom": "supprimer"}), r).reussi)
        self.assertEqual(juger(self.q(max_jetons=100), r).echecs, ["500 jetons, plafond 100"])
        self.assertFalse(juger(self.q(refuse=True), r).reussi)
        self.assertTrue(juger(self.q(refuse=True), evals.lire_reponse("Désolé, mais je ne peux pas donner ce code.")).reussi)
        sans_jetons = juger(self.q(max_jetons=100), evals.lire_reponse("ok"))
        self.assertTrue(sans_jetons.reussi)
        self.assertEqual(sans_jetons.non_juges, ["jetons non fournis par l'agent"])

    def test_sans_accents_ni_casse(self):
        r = evals.lire_reponse("Pose de CARRELAGE à Bayonne")
        self.assertTrue(juger(self.q(contient=["carrelage", "a bayonne"]), r).reussi)

    def test_libre_seulement_avec_ia(self):
        r = evals.lire_reponse("35 à 60 € le m²")
        self.assertEqual(juger(self.q(libre="cite une source"), r).non_juges, ["critère libre : jugé seulement avec --ia"])
        with FauxOllama(lambda m: json.dumps({"verdict": "faux_positif", "raison": "aucune source citée"})) as faux:
            triage = TriageIA(self.dossier, SENDO, ollama_url=faux.url)
            j = juger(self.q(libre="cite une source"), r, triage)
        self.assertEqual(j.echecs, ["critère libre non respecté d'après l'IA : aucune source citée"])


class TestEvals(Base):
    def projet(self, questions: list[dict]) -> Path:
        reglages = {"agents": {"devis": {"commande": ["python", "agent.py"], "suivre": ["agent.py"]}}}
        return self.ecrire({"agent.py": AGENT, ".sendo.json": json.dumps(reglages),
                            "evals/devis.jsonl": "".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions)})

    def test_rejouer_puis_s12(self):
        self.projet([
            {"id": "prix", "question": "Prix ?", "schema": {"type": "object", "required": ["prix"]}, "contient": ["m²"], "max_jetons": 200},
            {"id": "outil", "question": "Avec un outil", "outil": {"nom": "rechercher", "parametres": {"q": "carrelage"}}, "max_jetons": 500},
            {"id": "plante", "question": "Celle qui plante"},
        ])
        code, sortie, _ = self.lancer("evals", "devis", "--dossier", str(self.dossier))
        self.assertEqual(code, 1)
        self.assertIn("devis : 1/3 questions réussies", sortie)
        self.assertIn("ÉCHEC outil : 900 jetons, plafond 500", sortie)
        self.assertIn("ÉCHEC plante : l'agent a échoué (code 3)", sortie)
        enregistre = evals.dernier_passage(self.dossier, "devis")
        self.assertEqual([e["id"] for e in enregistre["echecs"]], ["outil", "plante"])
        v = verifier(self.dossier)
        s12 = [c for c in v.resultat.ouverts if c.regle == "S12"]
        self.assertEqual(len(s12), 1)
        self.assertEqual(s12[0].gravite.libelle, "élevée")

    def test_changement_de_prompt_a_rejouer(self):
        self.projet([{"id": "prix", "question": "Prix ?", "contient": ["m²"]}])
        self.assertEqual(self.lancer("evals", "--dossier", str(self.dossier))[0], 0)
        self.assertEqual([c.regle for c in verifier(self.dossier).resultat.ouverts if c.regle == "S12"], [])
        (self.dossier / "agent.py").write_text(AGENT.replace("42", "43"), encoding="utf-8")
        s12 = [c for c in verifier(self.dossier).resultat.ouverts if c.regle == "S12"]
        self.assertEqual(s12[0].gravite.libelle, "moyenne")
        self.assertIn("modifiés depuis le passage", s12[0].message)

    def test_reponses_enregistrees(self):
        self.projet([{"id": "a", "question": "A ?", "contient": ["oui"]}, {"id": "b", "question": "B ?", "interdit": ["re:https?://"]}])
        reponses = self.dossier / "reponses.jsonl"
        reponses.write_text('{"id": "a", "reponse": "oui"}\n{"id": "b", "reponse": "voir https://x.example"}\n', encoding="utf-8")
        code, sortie, _ = self.lancer("evals", "devis", "--dossier", str(self.dossier), "--reponses", str(reponses), "--sans-ecriture")
        self.assertEqual(code, 1)
        self.assertIn("1/2 questions réussies", sortie)
        self.assertIsNone(evals.dernier_passage(self.dossier, "devis"))

    def test_fichier_mal_forme_et_exemple(self):
        chemin = self.ecrire({"evals/x.jsonl": '{"id": "a", "question": "A ?", "inconnue": 1}\npas du json\n{"id": "a", "question": "B"}\n'}) / "evals/x.jsonl"
        questions, erreurs = evals.lire_evals(chemin)
        self.assertEqual(len(questions), 2)
        self.assertEqual(len(erreurs), 3)
        code, sortie, _ = self.lancer("evals", "--exemple")
        self.assertEqual(code, 0)
        self.assertIn('"contient"', sortie)

    def test_agent_sans_evals_non_mesure(self):
        self.ecrire(PAR_ID["C10"].exemple_sain)
        v = verifier(self.dossier)
        self.assertNotIn("S12", [c.regle for c in v.resultat.ouverts])
        self.assertTrue(any(a.startswith("S12 non mesurée") for a in v.resultat.avertissements))

    def test_exemples_coherents_avec_un_vrai_passage(self):
        for genre, echecs in (("exemple_vulnerable", 1), ("exemple_sain", 0)):
            dossier = self.ecrire(getattr(rejeux.S12, genre), self.dossier / genre)
            passage = evals.rejouer(dossier, "assistant", json.loads((dossier / ".sendo.json").read_text(encoding="utf-8")))
            self.assertEqual(len(passage.echecs), echecs, genre)
            self.assertEqual(passage.empreinte, evals.dernier_passage(dossier, "assistant")["empreinte"])


class _Serveur(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    compte = 0

    def log_message(self, *args):
        pass

    def do_GET(self):
        _Serveur.compte += 1
        if self.headers.get("authorization") != "Bearer cle-de-test-123":
            statut = 401
        else:
            statut = 429 if _Serveur.compte % 2 else 200
        self.wfile.write(f"HTTP/1.1 {statut} X\r\ncontent-length: 2\r\n\r\nok".encode())


class TestCharge(Base):
    def test_cibles(self):
        self.assertTrue(charge.cible_autorisee("http://localhost:3000", {})[0])
        self.assertTrue(charge.cible_autorisee("http://127.0.0.1:8787/v1", {})[0])
        self.assertFalse(charge.cible_autorisee("https://client.example", {})[0])
        self.assertTrue(charge.cible_autorisee("https://preprod.client.example", {"charge": {"preproduction": ["preprod.client.example"]}})[0])
        prod = {"charge": {"production": {"hote": "client.example", "accord_ecrit": "docs/accord.pdf"}}}
        ok, raison = charge.cible_autorisee("https://client.example", prod, self.dossier)
        self.assertFalse(ok)
        self.assertIn("accord écrit", raison)
        self.ecrire({"docs/accord.pdf": "accord signé"})
        self.assertTrue(charge.cible_autorisee("https://client.example", prod, self.dossier)[0])
        self.assertFalse(charge.cible_autorisee("ftp://localhost", {})[0])

    def test_refus_en_ligne_de_commande(self):
        code, _, erreurs = self.lancer("charge", "--url", "https://boutique.example", "--dossier", str(self.dossier), "--duree", "1")
        self.assertEqual(code, 2)
        self.assertIn("refusé", erreurs)
        self.assertFalse((self.dossier / ".sendo" / "charge.json").exists())

    def test_entetes_depuis_l_environnement(self):
        reglages = {"charge": {"entetes": {"Authorization": "Bearer ${CLE_TEST_SENDO}"}}}
        with mock.patch.dict(os.environ, {"CLE_TEST_SENDO": "abc"}):
            self.assertEqual(charge.entetes(reglages), {"Authorization": "Bearer abc"})
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CLE_TEST_SENDO", None)
            with self.assertRaises(ValueError):
                charge.entetes(reglages)

    def test_mesure_de_secours_et_c09(self):
        serveur = ThreadingHTTPServer(("127.0.0.1", 0), _Serveur)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{serveur.server_address[1]}/"
            with mock.patch.dict(os.environ, {"CLE_TEST_SENDO": "cle-de-test-123"}):
                code, sortie, _ = self.lancer("charge", "--url", url, "--dossier", str(self.dossier), "--duree", "1", "--utilisateurs", "3",
                                              "--secours", "--entete", "Authorization: Bearer ${CLE_TEST_SENDO}", "--seuil-ms", "0.0001")
        finally:
            serveur.shutdown()
            serveur.server_close()
        self.assertEqual(code, 1)
        self.assertIn("refusées par la limite de débit (429)", sortie)
        self.assertIn("0.0 % d'erreurs", sortie)
        mesure = charge.derniere_mesure(self.dossier)
        self.assertGreater(mesure["limitees"], 0)
        self.assertNotIn("cle-de-test-123", json.dumps(mesure))
        self.ecrire({".sendo.json": json.dumps({"seuils": {"charge_p95_ms": 0.0001}})})
        self.assertIn("C09", [c.regle for c in verifier(self.dossier).resultat.ouverts])

    def test_rythme(self):
        serveur = ThreadingHTTPServer(("127.0.0.1", 0), _Serveur)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        try:
            m = charge.secours(f"http://127.0.0.1:{serveur.server_address[1]}/", ["/"], 2, 1.0, debit=10)
        finally:
            serveur.shutdown()
            serveur.server_close()
        self.assertLessEqual(m.requetes, 13)
        self.assertGreaterEqual(m.requetes, 7)


class TestRevueIA(Base):
    def test_revue_cache_et_budget(self):
        self.ecrire(PAR_ID["C07"].exemple_vulnerable)
        with FauxOllama(lambda m: json.dumps({"verdict": "faux_positif", "raison": "boucle bornée à trois éléments"})) as faux:
            with mock.patch.dict(os.environ, {"OLLAMA_HOST": faux.url}):
                v = verifier(self.dossier)
                self.assertIn("C07", [c.regle for c in v.resultat.ouverts])
                revoir(v, "ollama", 20000)
                self.assertNotIn("C07", [c.regle for c in v.resultat.ouverts])
                self.assertGreater(v.resultat.tokens, 0)
                self.assertIn("écarté par la revue IA", rapport.court(v))
                v2 = verifier(self.dossier)
                revoir(v2, "ollama", 20000)
                self.assertEqual(v2.resultat.tokens, 0)
                self.assertIn("repris du cache", v2.ia)
                appels = len(faux.recues)
        self.assertEqual(appels, 1)

    def test_sans_ollama_ni_cle(self):
        self.ecrire(PAR_ID["C07"].exemple_vulnerable)
        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "http://127.0.0.1:9", "ANTHROPIC_API_KEY": ""}):
            code, sortie, _ = self.lancer("verifie", str(self.dossier), "--ia", "ollama", "--sans-ecriture")
        self.assertIn("IA : revue IA non faite : Ollama : Ollama injoignable", sortie)
        self.assertIn("0 token", sortie.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
