"""Coût par requête des appels aux modèles : jetons estimés et prix, sans appeler aucun modèle.

L'estimation est volontairement simple : 4 caractères par jeton pour le texte fixe du prompt (chaînes du
code), plus la sortie maximale demandée (max_tokens, num_predict). Le contenu variable (saisie, page,
données) n'est pas connu avant l'exécution : il est signalé à part, avec son plafond s'il en a un.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ikerle.analyse import APPEL_LLM, texte_entre_parentheses
from ikerle.modeles import Fichier, Projet

from . import code
from .mesures import OPTIONS

# Tarifs publics d'Anthropic (dollars par million de jetons, entrée et sortie) : tarifs.json, à mettre à jour à chaque
# changement de prix. Un autre modèle ou un tarif négocié se renseigne dans .sendo.json : {"tarifs": {"modele": [entree, sortie]}}.
_DONNEES = json.loads((Path(__file__).with_name("tarifs.json")).read_text(encoding="utf-8"))
TARIFS: dict[str, tuple[float, float]] = {nom: (float(e), float(s)) for nom, (e, s) in _DONNEES["modeles"].items()}
DATE_TARIFS: str = _DONNEES["date"]
CARACTERES_PAR_JETON = 4

SORTIE = re.compile(r"\b(max_tokens|max_completion_tokens|max_output_tokens|maxTokens|maxOutputTokens|num_predict)\b['\"]?\s*[:=]\s*(\d[\d_]*)")
CONTEXTE = re.compile(r"\bnum_ctx\b['\"]?\s*[:=]\s*(\d[\d_]*)")
MODELE = re.compile(r"\bmodel\b['\"]?\s*[:=]\s*(?:['\"`]([\w.:\-/]+)['\"`]|([\w.$]+))")
MODELE_FOURNISSEUR = re.compile(r"\b(anthropic|openai|google|mistral|ollama)\s*\(\s*['\"`]([\w.:\-/]+)['\"`]")


@dataclass
class CoutAppel:
    chemin: str
    ligne: int
    fournisseur: str
    modele: str
    entree_fixe: int  # jetons du texte fixe (prompt système, consignes)
    variable: bool  # une partie du contenu n'est connue qu'à l'exécution
    plafond_entree: Optional[int]  # num_ctx d'Ollama : au-delà, le modèle coupe
    sortie_max: Optional[int]
    prix: Optional[tuple[float, float]]  # dollars par million de jetons ; (0, 0) pour un modèle local

    @property
    def local(self) -> bool:
        return self.fournisseur == "Ollama"

    @property
    def cout_max(self) -> Optional[float]:
        """Coût en dollars du texte fixe et de la sortie maximale (hors contenu variable)."""
        if self.prix is None:
            return None
        entree, sortie = self.prix
        return (self.entree_fixe * entree + (self.sortie_max or 0) * sortie) / 1_000_000

    def en_mots(self) -> str:
        morceaux = [f"{self.chemin}:{self.ligne}", f"{self.modele or '?'} ({self.fournisseur})" if self.modele else self.fournisseur]
        plafond = f" (plafond num_ctx {_milliers(self.plafond_entree)})" if self.plafond_entree else ""
        if self.entree_fixe == 0:
            entree = f"entrée : contenu variable seulement{plafond}"
        else:
            entree = f"entrée ~{_milliers(self.entree_fixe)} jetons fixes" + (f" + contenu variable{plafond}" if self.variable else "")
        morceaux.append(entree)
        morceaux.append(f"sortie ≤ {_milliers(self.sortie_max)}" if self.sortie_max else "sortie sans plafond")
        if self.local:
            morceaux.append("0 $ (modèle local)")
        elif not self.modele:
            morceaux.append("modèle choisi à l'exécution : coût non chiffré")
        elif self.cout_max is None:
            morceaux.append("tarif inconnu (à renseigner dans .sendo.json, clé « tarifs »)")
        else:
            morceaux.append(f"≈ {_dollars(self.cout_max)} par requête{' hors contenu variable' if self.variable else ''}")
        return " · ".join(morceaux)

    def en_json(self) -> dict:
        return {"chemin": self.chemin, "ligne": self.ligne, "fournisseur": self.fournisseur, "modele": self.modele,
                "jetons_entree_fixes": self.entree_fixe, "contenu_variable": self.variable, "plafond_entree": self.plafond_entree,
                "jetons_sortie_max": self.sortie_max, "cout_max_dollars": None if self.cout_max is None else round(self.cout_max, 6)}


def _milliers(n: Optional[int]) -> str:
    return f"{n:,}".replace(",", " ") if n is not None else "?"


def _dollars(x: float) -> str:
    return f"{x:.4f} $".replace(".", ",") if x < 0.1 else f"{x:.2f} $".replace(".", ",")


def tarif(modele: str) -> Optional[tuple[float, float]]:
    propres = OPTIONS.get().reglages.get("tarifs")
    if isinstance(propres, dict) and isinstance(propres.get(modele), (list, tuple)) and len(propres[modele]) == 2:
        return float(propres[modele][0]), float(propres[modele][1])
    return TARIFS.get(re.sub(r"-\d{8}$", "", modele))


def fournisseur(texte_appel: str, texte_fichier: str) -> str:
    if re.search(r"/api/(chat|generate)\b|\bollama\b", texte_appel, re.I):
        return "Ollama"
    if re.search(r"/v1/messages\b|messages\.create|messages\.stream|\banthropic\(", texte_appel) or (
            re.search(r"\bmessages\.(create|stream)\b", texte_appel) and "anthropic" in texte_fichier.lower()):
        return "Anthropic"
    if re.search(r"generateContent|generate_content|\bgoogle\(", texte_appel):
        return "Gemini"
    if re.search(r"chat/completions|completions\.create|responses\.create|\bopenai\(", texte_appel):
        return "OpenAI ou compatible"
    if "anthropic" in texte_fichier.lower():
        return "Anthropic"
    return "fournisseur non reconnu"


def _resoudre_nom(nom: str, projet: Projet) -> str:
    """Valeur littérale d'un nom de modèle lu dans la configuration (``CONFIG.modele`` → « qwen3:8b »)."""
    dernier = re.escape(nom.split(".")[-1])
    motif = re.compile(rf"^.*?\b{dernier}\b['\"]?\s*[:=](?!=)(.*)$", re.M)
    for f in projet.fichiers:
        if not f.est_code:
            continue
        for m in motif.finditer(f.texte):
            # La valeur par défaut est le dernier littéral de la ligne : os.environ.get("MODELE", "claude-haiku-5-5").
            valeurs = [v for v in re.findall(r"['\"`]([\w.:\-/]{3,})['\"`]", m.group(1)) if not v.startswith(("http", "/"))]
            if valeurs and re.search(r"\d|:", valeurs[-1]):
                return valeurs[-1]
    return ""


def _texte_constantes(f: Fichier) -> dict[str, str]:
    """Chaînes affectées à un nom au niveau du module (prompts déclarés en constante)."""
    if f.est_python and isinstance(f.ast, ast.Module):
        noms = {}
        for n in f.ast.body:
            if isinstance(n, ast.Assign) and isinstance(n.value, (ast.Constant, ast.JoinedStr)):
                texte = n.value.value if isinstance(n.value, ast.Constant) else "".join(
                    str(v.value) for v in n.value.values if isinstance(v, ast.Constant))
                for cible in n.targets:
                    if isinstance(cible, ast.Name) and isinstance(texte, str):
                        noms[cible.id] = texte
        return noms
    if f.est_js:
        noms = {}
        litteraux = dict(code.chaines_js(f.texte))
        for m in re.finditer(r"^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*[`'\"]", f.texte, re.M):
            ligne = f.ligne_de(m.end())
            if ligne in litteraux:
                noms[m.group(1)] = litteraux[ligne]
        return noms
    return {}


def texte_appel(f: Fichier, ligne: int) -> str:
    """Texte de l'appel qui commence à cette ligne (arguments compris)."""
    if f.est_python and f.ast is not None:
        for n in ast.walk(f.ast):
            if isinstance(n, ast.Call) and n.lineno == ligne:
                return ast.unparse(n)
    debut = sum(len(x) + 1 for x in f.lignes[:ligne - 1])
    propre = code.nettoyer_js(f.texte) if f.est_js else f.texte
    p = propre.find("(", debut)
    if p < 0:
        return f.lignes[ligne - 1] if ligne <= len(f.lignes) else ""
    return f.texte[debut:p] + texte_entre_parentheses(f.texte, p, 6000)


def estimer(f: Fichier, ligne: int, projet: Projet) -> CoutAppel:
    appel = texte_appel(f, ligne)
    qui = fournisseur(appel, f.texte)
    modele = ""
    m = MODELE.search(appel) or MODELE_FOURNISSEUR.search(appel)
    if m and m.re is MODELE:
        modele = m.group(1) or _texte_constantes(f).get(m.group(2) or "", "") or _resoudre_nom(m.group(2) or "", projet)
    elif m:
        modele = m.group(2)
    constantes = _texte_constantes(f)
    litteraux = [t for _, t in (code.chaines_js(appel) if f.est_js else _chaines_python(appel))]
    fixes = [t for t in litteraux if len(t) >= 20 and not re.match(r"https?://", t) and t != modele]
    fixes += [texte for nom, texte in constantes.items() if re.search(rf"\b{re.escape(nom)}\b", appel) and len(texte) >= 20]
    variable = not fixes or bool(re.search(r"\$\{|\bf['\"]", appel)) or any(
        m.group(2) not in constantes
        for m in re.finditer(r"\b(content|messages|prompt|input|contents)\b['\"]?\s*[:=]\s*([A-Za-z_$][\w$]*)(?![\w$]*\s*\()", appel))
    sortie = SORTIE.search(appel)
    contexte = CONTEXTE.search(appel)
    prix = (0.0, 0.0) if qui == "Ollama" else (tarif(modele) if modele else None)
    return CoutAppel(
        chemin=f.chemin, ligne=ligne, fournisseur=qui, modele=modele,
        entree_fixe=sum(len(t) for t in fixes) // CARACTERES_PAR_JETON, variable=variable,
        plafond_entree=int(contexte.group(1).replace("_", "")) if contexte else None,
        sortie_max=int(sortie.group(2).replace("_", "")) if sortie else None, prix=prix,
    )


def _chaines_python(texte: str) -> list[tuple[int, str]]:
    try:
        arbre = ast.parse(texte)
    except SyntaxError:
        return []
    return [(0, n.value) for n in ast.walk(arbre) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def appels_modele(f: Fichier) -> list[int]:
    """Lignes de tous les vrais appels à un modèle du fichier (voir ``_commun.appel_modele``)."""
    from .regles._commun import CLIENT_HTTP_PY, POINT_LLM, appel_modele

    if appel_modele(f) is None:
        return []
    lignes = set()
    if f.est_python and f.ast is not None:
        for n in ast.walk(f.ast):
            if isinstance(n, ast.Call):
                nom = ast.unparse(n.func)
                if APPEL_LLM.search(nom + "(") or (CLIENT_HTTP_PY.search(nom) and POINT_LLM.search(ast.unparse(n))):
                    lignes.add(n.lineno)
    elif f.est_js:
        propre = code.nettoyer_js(f.texte)
        lignes.update(f.ligne_de(m.start()) for m in APPEL_LLM.finditer(propre))
        for m in re.finditer(r"(?<![\w$.])fetch\s*\(", propre):
            if POINT_LLM.search(texte_entre_parentheses(f.texte, m.end() - 1, 600)):
                lignes.add(f.ligne_de(m.start()))
    return sorted(lignes)
