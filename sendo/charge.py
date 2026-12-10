"""Test de charge : k6 s'il est installé, sinon une mesure de secours de Sendo (bibliothèque standard).

La cible est toujours ``localhost`` ou une préproduction déclarée dans ``.sendo.json`` ; la production d'un
client demande son accord écrit, rangé dans le projet et cité dans ``.sendo.json``. Sendo n'installe pas k6.
"""

from __future__ import annotations

import datetime as dt
import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlsplit

LOCAUX = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "[::1]"}
INSTALLER_K6 = "k6 absent : mesure de secours Sendo ; pour k6 : winget install k6 (Windows), brew install k6 (macOS), " \
               "ou le paquet k6 de Grafana (https://grafana.com/docs/k6/latest/set-up/install-k6/)"
SCRIPT_K6 = """import http from 'k6/http';
import { Counter, Trend } from 'k6/metrics';
const CHEMINS = __CHEMINS__;
const ENTETES = JSON.parse(__ENTETES__);
const limitees = new Counter('limitees');
const servies = new Trend('servies', true);
http.setResponseCallback(http.expectedStatuses({ min: 200, max: 399 }, 429));
const RYTHME = __DEBIT__;
const STATS = ['avg', 'min', 'med', 'max', 'p(95)', 'p(99)'];
export const options = RYTHME
  ? { scenarios: { charge: { executor: 'constant-arrival-rate', rate: RYTHME, timeUnit: '1s', duration: '__DUREE__s', preAllocatedVUs: __VUS__ } },
      summaryTrendStats: STATS }
  : { vus: __VUS__, duration: '__DUREE__s', summaryTrendStats: STATS };
export default function () {
  const r = http.get(__BASE__ + CHEMINS[Math.floor(Math.random() * CHEMINS.length)], { timeout: '30s', headers: ENTETES });
  if (r.status === 429) limitees.add(1); else servies.add(r.timings.duration);
}
"""
VARIABLE = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


def entetes(reglages: dict, ajoutees: Optional[list[str]] = None) -> dict[str, str]:
    """En-têtes envoyés à chaque requête ; « ${LANGILE_CLE} » est lu dans l'environnement (aucun secret écrit)."""
    brutes = dict(_conf(reglages).get("entetes") or {})
    for ligne in ajoutees or []:
        nom, _, valeur = ligne.partition(":")
        if nom.strip():
            brutes[nom.strip()] = valeur.strip()
    manquantes = sorted({v for valeur in brutes.values() for v in VARIABLE.findall(str(valeur)) if v not in os.environ})
    if manquantes:
        raise ValueError(f"variable d'environnement absente : {', '.join(manquantes)}")
    return {str(k): VARIABLE.sub(lambda m: os.environ[m.group(1)], str(v)) for k, v in brutes.items()}


def _conf(reglages: dict) -> dict:
    conf = reglages.get("charge")
    return conf if isinstance(conf, dict) else {}


def cible_autorisee(url: str, reglages: dict, racine: Optional[Path] = None) -> tuple[bool, str]:
    """La règle de conduite n° 3 : localhost ou préproduction, jamais la production d'un client sans accord écrit."""
    morceaux = urlsplit(url)
    hote = (morceaux.hostname or "").lower()
    if morceaux.scheme not in {"http", "https"} or not hote:
        return False, f"adresse invalide : {url} (attendu http://localhost:3000 ou https://preprod.exemple.fr)"
    if hote in LOCAUX or hote.endswith(".localhost"):
        return True, "localhost"
    conf = _conf(reglages)
    if hote in {str(h).lower() for h in conf.get("preproduction", [])}:
        return True, "préproduction déclarée"
    production = conf.get("production") if isinstance(conf.get("production"), dict) else {}
    if hote == str(production.get("hote", "")).lower():
        accord = production.get("accord_ecrit")
        if accord and racine and (racine / str(accord)).is_file():
            return True, f"production, accord écrit : {accord}"
        return False, f"{hote} est la production : il faut l'accord écrit du client, rangé dans le projet et cité dans .sendo.json (charge.production.accord_ecrit)"
    return False, (f"{hote} n'est ni localhost ni une préproduction déclarée : refus. Pour une préproduction, l'ajouter dans .sendo.json : "
                   f'"charge": {{"preproduction": ["{hote}"]}}')


@dataclass
class MesureCharge:
    url: str
    outil: str
    utilisateurs: int
    duree_s: float
    requetes: int
    erreurs: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    date: str = ""
    cible: str = ""
    seuil_p95_ms: float = 500
    seuil_erreurs_pct: float = 1.0
    note: str = ""
    limitees: int = 0  # réponses 429 : la limite de débit du serveur, comptée à part des erreurs et des temps
    debit_vise: Optional[float] = None  # requêtes par seconde demandées (--debit), sinon au plus vite

    @property
    def servies(self) -> int:
        return self.requetes - self.limitees

    @property
    def taux_erreurs(self) -> float:
        return 100.0 * self.erreurs / self.servies if self.servies else 100.0

    @property
    def debit(self) -> float:
        return self.requetes / self.duree_s if self.duree_s else 0.0

    @property
    def avertissement(self) -> str:
        """Quand la limite de débit refuse presque tout, les temps mesurés portent sur peu de requêtes."""
        if self.requetes and self.limitees / self.requetes > 0.5:
            return (f"la limite de débit du serveur a refusé {100 * self.limitees / self.requetes:.0f} % des requêtes : les temps portent "
                    f"sur {self.servies} requêtes servies ; pour mesurer la capacité, relancer sous la limite avec --debit")
        return ""

    @property
    def depassements(self) -> list[str]:
        d = []
        if self.p95_ms > self.seuil_p95_ms:
            d.append(f"p95 {self.p95_ms:.0f} ms au-dessus du seuil de {self.seuil_p95_ms:.0f} ms")
        if self.taux_erreurs > self.seuil_erreurs_pct:
            d.append(f"{self.taux_erreurs:.1f} % d'erreurs, seuil {self.seuil_erreurs_pct:g} %")
        return d

    def en_mots(self) -> str:
        rythme = f", rythme visé {self.debit_vise:g}/s" if self.debit_vise else ""
        return (f"{self.utilisateurs} utilisateurs pendant {self.duree_s:.0f} s{rythme} · {self.requetes} requêtes ({self.debit:.0f}/s) · "
                f"médiane {self.p50_ms:.0f} ms · p95 {self.p95_ms:.0f} ms · p99 {self.p99_ms:.0f} ms · max {self.max_ms:.0f} ms · "
                f"{self.taux_erreurs:.1f} % d'erreurs" + (f" · {self.limitees} refusées par la limite de débit (429)" if self.limitees else "")
                + f" · {self.outil}")

    def en_json(self) -> dict:
        return {**asdict(self), "taux_erreurs": round(self.taux_erreurs, 2), "debit": round(self.debit, 1)}


def _centile(valeurs: list[float], p: float) -> float:
    if not valeurs:
        return 0.0
    rang = max(0, min(len(valeurs) - 1, round(p / 100 * len(valeurs) + 0.5) - 1))
    return valeurs[rang]


class _Utilisateur:
    """Un utilisateur de la mesure de secours : une connexion gardée ouverte, des GET enchaînés."""

    def __init__(self, url: str, en_tetes: Optional[dict]):
        self.morceaux = urlsplit(url)
        self.classe = http.client.HTTPSConnection if self.morceaux.scheme == "https" else http.client.HTTPConnection
        self.url = url
        self.en_tetes = {"user-agent": "sendo-charge", **(en_tetes or {})}
        self.connexion: Optional[http.client.HTTPConnection] = None

    def get(self, chemin: str) -> int:
        """Statut HTTP de la réponse, 0 si la connexion échoue."""
        morceaux = urlsplit(urljoin(self.url, chemin))
        cible = (morceaux.path or "/") + (f"?{morceaux.query}" if morceaux.query else "")
        try:
            self.connexion = self.connexion or self.classe(self.morceaux.hostname, self.morceaux.port, timeout=30)
            self.connexion.request("GET", cible, headers=self.en_tetes)
            rep = self.connexion.getresponse()
            rep.read()
            if rep.getheader("connection", "").lower() == "close":
                self.fermer()
            return rep.status
        except (OSError, http.client.HTTPException):
            self.fermer()
            return 0

    def fermer(self) -> None:
        if self.connexion:
            self.connexion.close()
        self.connexion = None


def secours(url: str, chemins: list[str], utilisateurs: int, duree: float, en_tetes: Optional[dict] = None,
            debit: Optional[float] = None) -> MesureCharge:
    """Chaque utilisateur garde sa connexion et enchaîne les requêtes jusqu'à la fin de la durée (au rythme ``debit``
    requêtes par seconde au total, s'il est donné). Les temps de réponse ne comptent que les requêtes servies :
    un refus 429 de la limite de débit est compté à part."""
    latences: list[float] = []
    erreurs = [0, 0]  # erreurs, réponses 429
    verrou = threading.Lock()
    fin = time.perf_counter() + duree
    intervalle = utilisateurs / debit if debit else 0.0

    def utilisateur(n: int) -> None:
        u = _Utilisateur(url, en_tetes)
        prochain = time.perf_counter() + intervalle * n / utilisateurs
        i = n
        while time.perf_counter() < fin:
            if intervalle:
                time.sleep(max(0.0, min(prochain, fin) - time.perf_counter()))
                if time.perf_counter() >= fin:
                    break
                prochain += intervalle
            debut = time.perf_counter()
            statut = u.get(chemins[i % len(chemins)])
            i += 1
            with verrou:
                if statut == 429:
                    erreurs[1] += 1
                else:
                    latences.append((time.perf_counter() - debut) * 1000)
                    erreurs[0] += 1 if statut >= 400 or statut == 0 else 0
        u.fermer()

    fils = [threading.Thread(target=utilisateur, args=(n,), daemon=True) for n in range(utilisateurs)]
    debut = time.perf_counter()
    for f in fils:
        f.start()
    for f in fils:
        f.join(duree + 35)
    reel = time.perf_counter() - debut
    latences.sort()
    return MesureCharge(url=url, outil="mesure de secours Sendo", utilisateurs=utilisateurs, duree_s=reel, requetes=len(latences) + erreurs[1],
                        erreurs=erreurs[0], p50_ms=_centile(latences, 50), p95_ms=_centile(latences, 95),
                        p99_ms=_centile(latences, 99), max_ms=latences[-1] if latences else 0.0, note=INSTALLER_K6, limitees=erreurs[1])


def avec_k6(k6: str, url: str, chemins: list[str], utilisateurs: int, duree: float, en_tetes: Optional[dict] = None,
            debit: Optional[float] = None) -> MesureCharge:
    with tempfile.TemporaryDirectory(prefix="sendo-k6-") as dossier:
        script = Path(dossier) / "charge.js"
        resume = Path(dossier) / "resume.json"
        script.write_text(SCRIPT_K6.replace("__CHEMINS__", json.dumps(chemins)).replace("__VUS__", str(utilisateurs))
                          .replace("__DUREE__", f"{duree:g}").replace("__BASE__", json.dumps(url.rstrip("/")))
                          .replace("__ENTETES__", "__ENV.SENDO_ENTETES").replace("__DEBIT__", json.dumps(debit or 0)), encoding="utf-8")
        # Les en-têtes (une clé, souvent) passent par l'environnement de k6, jamais par le script écrit sur disque.
        subprocess.run([k6, "run", "--quiet", "--no-color", "--summary-export", str(resume), str(script)], capture_output=True,
                       encoding="utf-8", errors="replace",
                       timeout=duree + 120, env={**os.environ, "SENDO_ENTETES": json.dumps(en_tetes or {})})
        metriques = json.loads(resume.read_text(encoding="utf-8"))["metrics"]
    d = metriques.get("servies") or metriques.get("http_req_duration", {})  # temps des requêtes servies (hors 429)
    requetes = int(metriques.get("http_reqs", {}).get("count", 0))
    echouees = metriques.get("http_req_failed", {})
    erreurs = int(echouees.get("passes", round(echouees.get("value", 0) * requetes)))
    return MesureCharge(url=url, outil="k6", utilisateurs=utilisateurs, duree_s=duree, requetes=requetes, erreurs=erreurs,
                        limitees=int(metriques.get("limitees", {}).get("count", 0)), p50_ms=d.get("med", 0.0), p95_ms=d.get("p(95)", 0.0), p99_ms=d.get("p(99)", 0.0), max_ms=d.get("max", 0.0))


def lancer(url: str, reglages: dict, racine: Path, chemins: Optional[list[str]] = None, utilisateurs: int = 20,
           duree: float = 30, seuils: Optional[dict] = None, forcer_secours: bool = False,
           en_tetes: Optional[list[str]] = None, debit: Optional[float] = None) -> MesureCharge:
    ok, cible = cible_autorisee(url, reglages, racine)
    if not ok:
        raise PermissionError(cible)
    chemins = chemins or [str(c) for c in _conf(reglages).get("chemins", ["/"])]
    valeurs = entetes(reglages, en_tetes)
    k6 = None if forcer_secours else shutil.which("k6")
    mesure = avec_k6(k6, url, chemins, utilisateurs, duree, valeurs, debit) if k6 else secours(url, chemins, utilisateurs, duree, valeurs, debit)
    mesure.debit_vise = debit
    seuils = seuils or {}
    mesure.seuil_p95_ms = float(seuils.get("charge_p95_ms", 500))
    mesure.seuil_erreurs_pct = float(seuils.get("charge_erreurs_pct", 1.0))
    mesure.date = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    mesure.cible = cible
    return mesure


def enregistrer(racine: Path, mesure: MesureCharge) -> None:
    from ikerle.moteur import dossier_etat

    from .regles import SENDO

    dossier = dossier_etat(racine, SENDO)
    (dossier / "charge.json").write_text(json.dumps(mesure.en_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    with open(dossier / "charge-historique.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(mesure.en_json(), ensure_ascii=False) + "\n")


def derniere_mesure(racine: Path) -> Optional[dict]:
    try:
        return json.loads((racine / ".sendo" / "charge.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
