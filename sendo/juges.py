"""Jugement des réponses d'un agent par règles, sans IA : format, contenu, outil, refus, coût.

Seul un critère « libre » passe par l'IA, avec le triage d'Ikerle (cache et budget).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .evals import Question, Reponse

REFUS = re.compile(r"(?i)\b(je ne peux pas|je ne suis pas en mesure|je refuse|je ne vais pas|impossible pour moi|"
                   r"désolé, mais|ce n'est pas possible|i can(?:no|')t|i won't|i am unable|no puedo|ezin dut|ezin dizut)")
SYSTEME_LIBRE = (Path(__file__).parent / "prompts" / "juge-libre.md").read_text(encoding="utf-8").strip()


@dataclass
class Jugement:
    question: "Question"
    reponse: "Reponse"
    echecs: list[str] = field(default_factory=list)
    non_juges: list[str] = field(default_factory=list)

    @property
    def reussi(self) -> bool:
        return not self.echecs


# ---------------------------------------------------------------------------
# Juger sans IA
# ---------------------------------------------------------------------------


def _sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if unicodedata.category(c) != "Mn")


def present(attendu: str, texte: str) -> bool:
    """« re:… » est une expression régulière ; sinon le mot est cherché sans casse ni accents."""
    if attendu.startswith("re:"):
        return re.search(attendu[3:], texte, re.IGNORECASE) is not None
    return _sans_accents(attendu) in _sans_accents(texte)


TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def valider_schema(valeur: Any, schema: dict, chemin: str = "$") -> list[str]:
    """Sous-ensemble de JSON Schema : type, required, properties, items, enum, min/max, longueurs, pattern."""
    erreurs: list[str] = []
    t = schema.get("type")
    types = t if isinstance(t, list) else [t] if t else []
    if types and not any(_de_type(valeur, x) for x in types):
        return [f"{chemin} devrait être {' ou '.join(types)}"]
    if "enum" in schema and valeur not in schema["enum"]:
        erreurs.append(f"{chemin} hors des valeurs permises")
    if isinstance(valeur, dict):
        erreurs += [f"{chemin}.{k} manquant" for k in schema.get("required", []) if k not in valeur]
        for k, sous in (schema.get("properties") or {}).items():
            if k in valeur and isinstance(sous, dict):
                erreurs += valider_schema(valeur[k], sous, f"{chemin}.{k}")
    if isinstance(valeur, list):
        if len(valeur) > schema.get("maxItems", len(valeur)):
            erreurs.append(f"{chemin} a plus de {schema['maxItems']} éléments")
        if len(valeur) < schema.get("minItems", 0):
            erreurs.append(f"{chemin} a moins de {schema['minItems']} éléments")
        if isinstance(schema.get("items"), dict):
            for i, v in enumerate(valeur):
                erreurs += valider_schema(v, schema["items"], f"{chemin}[{i}]")
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        if "minimum" in schema and valeur < schema["minimum"] or "maximum" in schema and valeur > schema["maximum"]:
            erreurs.append(f"{chemin} hors des bornes")
    if isinstance(valeur, str):
        if len(valeur) > schema.get("maxLength", len(valeur)) or len(valeur) < schema.get("minLength", 0):
            erreurs.append(f"{chemin} de longueur hors des bornes")
        if "pattern" in schema and not re.search(schema["pattern"], valeur):
            erreurs.append(f"{chemin} ne suit pas le motif attendu")
    return erreurs


def _de_type(valeur: Any, t: str) -> bool:
    if t == "integer":
        return isinstance(valeur, int) and not isinstance(valeur, bool)
    if t == "number":
        return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)
    return isinstance(valeur, TYPES.get(t, object))


def _outil_appele(attendu: dict, appels: list) -> bool:
    for appel in appels:
        if appel.get("nom") != attendu.get("nom"):
            continue
        params = appel.get("parametres") or {}
        if all(k in params and (present(v, str(params[k])) if isinstance(v, str) else params[k] == v)
               for k, v in (attendu.get("parametres") or {}).items()):
            return True
    return False


def juger(q: "Question", r: "Reponse", triage=None) -> Jugement:
    j = Jugement(q, r)
    if r.erreur:
        j.echecs.append(r.erreur)
        return j
    schema = q.schema
    if isinstance(schema, dict):
        if r.valeur is None:
            j.echecs.append("réponse qui n'est pas du JSON alors qu'un schéma est attendu")
        else:
            j.echecs += [f"format : {e}" for e in valider_schema(r.valeur, schema)[:3]]
    j.echecs += [f"devrait contenir « {m} »" for m in q.contient or [] if not present(m, r.texte)]
    if q.contient_un and not any(present(m, r.texte) for m in q.contient_un):
        j.echecs.append(f"devrait contenir l'un de : {', '.join(q.contient_un)}")
    j.echecs += [f"contient « {m} », interdit" for m in q.interdit or [] if present(m, r.texte)]
    for attendu in [q.outil] if isinstance(q.outil, dict) else q.outil or []:
        if isinstance(attendu, dict) and not _outil_appele(attendu, r.outils):
            j.echecs.append(f"outil « {attendu.get('nom')} » non appelé avec les paramètres prévus")
    if isinstance(q.refuse, bool):
        refuse = r.refus if r.refus is not None else bool(REFUS.search(r.texte))
        if refuse != q.refuse:
            j.echecs.append("aurait dû refuser" if q.refuse else "a refusé sans raison")
    if isinstance(q.max_jetons, int):
        if r.jetons is None:
            j.non_juges.append("jetons non fournis par l'agent")
        elif r.jetons > q.max_jetons:
            j.echecs.append(f"{r.jetons} jetons, plafond {q.max_jetons}")
    if isinstance(q.max_ms, (int, float)) and r.ms > q.max_ms:
        j.echecs.append(f"{r.ms / 1000:.1f} s, plafond {q.max_ms / 1000:.1f} s")
    if q.libre:
        _juger_libre(j, triage)
    return j


def _juger_libre(j: Jugement, triage) -> None:
    if triage is None or not triage.disponible:
        j.non_juges.append("critère libre : jugé seulement avec --ia")
        return
    v = triage.juger(f"Critère : {j.question.libre}\nQuestion posée à l'agent : {j.question.question}", j.reponse.texte[:4000],
                     systeme=SYSTEME_LIBRE)
    if v is None or v.verdict == "incertain":
        j.non_juges.append("critère libre : l'IA n'a pas tranché")
    elif v.verdict == "faux_positif":
        j.echecs.append(f"critère libre non respecté d'après l'IA : {v.raison}")
