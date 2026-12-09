"""S. Solide, robustesse du code : S06, S07, S08 et S11 (phase 2). S09 et S10 : livraison.py."""

from __future__ import annotations

import ast
import re
from typing import Iterable

from ikerle.analyse import texte_entre_parentheses
from ikerle.modeles import Confiance, Constat, Fichier, Gravite, Projet, Regle
from ikerle.regles.sorties import D03

from .. import code
from ..mesures import est_test, mesurer
from . import _exemples as _ex
from ._commun import appel_modele, cibles, pluriel, resumer


def _commentee(f: Fichier, debut: int, fin: int) -> bool:
    """Un commentaire dans le bloc (ou juste après) dit que le silence est voulu."""
    for ligne in f.lignes[max(0, debut - 1):min(len(f.lignes), fin + 1)]:
        if "#" in ligne or "//" in ligne or "/*" in ligne:
            return True
    return False


# ---------------------------------------------------------------------------
# S06 · Appel réseau sans délai maximal
# ---------------------------------------------------------------------------

METHODES_REQUESTS = {"get", "post", "put", "patch", "delete", "head", "options", "request"}
FETCH = re.compile(r"(?<![\w$.])fetch\s*\(")


def _appels_python_sans_delai(f: Fichier) -> Iterable[tuple[int, str]]:
    arbre = f.ast
    if arbre is None:
        return
    for n in ast.walk(arbre):
        if not isinstance(n, ast.Call):
            continue
        fonction = n.func
        nom = ""
        if isinstance(fonction, ast.Attribute) and isinstance(fonction.value, ast.Name):
            if fonction.value.id == "requests" and fonction.attr in METHODES_REQUESTS:
                nom = f"requests.{fonction.attr}"
            elif fonction.attr == "urlopen":
                nom = "urlopen"
        elif isinstance(fonction, ast.Attribute) and fonction.attr == "urlopen":
            nom = "urlopen"
        elif isinstance(fonction, ast.Name) and fonction.id == "urlopen":
            nom = "urlopen"
        if not nom:
            continue
        if any(k.arg == "timeout" or k.arg is None for k in n.keywords):
            continue
        if nom == "urlopen" and len(n.args) >= 3:
            continue
        yield n.lineno, nom


def _fetch_sans_delai(f: Fichier) -> Iterable[tuple[int, str]]:
    propre = code.nettoyer_js(f.texte)
    for m in FETCH.finditer(propre):
        arguments = texte_entre_parentheses(f.texte, m.end() - 1, 2000)
        if re.search(r"\bsignal\b|AbortSignal|timeout", arguments):
            continue
        # fetch(url, options) : les options viennent d'ailleurs, on ne peut pas savoir.
        profondeur, virgule = 0, -1
        for i, c in enumerate(arguments):
            if c in "([{":
                profondeur += 1
            elif c in ")]}":
                profondeur -= 1
            elif c == "," and profondeur == 0:
                virgule = i
                break
        if virgule >= 0 and re.fullmatch(r"\s*[A-Za-z_$][\w$.]*\s*,?\s*", arguments[virgule + 1:]):
            continue
        yield f.ligne_de(m.start()), "fetch"


def detecter_s06(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in cibles(projet):
        appels = _appels_python_sans_delai(f) if f.est_python else _fetch_sans_delai(f) if f.chemin.endswith(code.EXTENSIONS_JS) else ()
        elements += [(f.chemin, ligne, nom) for ligne, nom in appels]
    yield from resumer(S06, elements, f"{pluriel(len(elements), 'appel')} réseau sans délai maximal", confiance=Confiance.A_VERIFIER)


S06 = Regle(
    id="S06", titre="Appel IA ou API sans gestion d'erreur, délai maximal ni nouvelle tentative", gravite=Gravite.ELEVEE, owasp=(),
    methode="R+IA",
    motif="requests.* et urlopen sans timeout ; fetch sans signal (AbortSignal.timeout) ; les SDK IA ont un délai par défaut",
    conditions="code de l'application",
    correctif="délai maximal (timeout, AbortSignal.timeout), nouvelles tentatives espacées, message d'erreur clair",
    exemple_vulnerable=_ex.projet({"meteo.py": '"""Météo du chantier."""\n\nimport requests\n\n\ndef meteo(ville: str) -> dict:\n'
                                   '    """Prévisions du jour."""\n    return requests.get(f"https://meteo.exemple.fr/{ville}").json()\n\n\n'
                                   'if __name__ == "__main__":\n    print(meteo("Bayonne"))\n'}),
    exemple_sain=_ex.projet({"meteo.py": '"""Météo du chantier."""\n\nimport requests\n\n\ndef meteo(ville: str) -> dict:\n'
                             '    """Prévisions du jour."""\n    return requests.get(f"https://meteo.exemple.fr/{ville}", timeout=10).json()\n\n\n'
                             'if __name__ == "__main__":\n    print(meteo("Bayonne"))\n'}),
    detecter=detecter_s06, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# S07 · Erreurs avalées en silence
# ---------------------------------------------------------------------------

LARGES = {"Exception", "BaseException"}
CATCH_VIDE = re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}|\.catch\(\s*(?:\(\s*\w*\s*\)|\w+)\s*=>\s*(?:\{\s*\}|null|undefined)\s*\)")


def _silencieux(handler: ast.ExceptHandler) -> bool:
    corps = handler.body
    return len(corps) == 1 and (isinstance(corps[0], ast.Pass) or (isinstance(corps[0], ast.Expr) and isinstance(corps[0].value, ast.Constant)
                                                                     and corps[0].value.value is Ellipsis))


def _large(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    noms = [handler.type] if not isinstance(handler.type, ast.Tuple) else list(handler.type.elts)
    return any(isinstance(n, ast.Name) and n.id in LARGES for n in noms)


def detecter_s07(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in cibles(projet):
        if f.est_python and f.ast is not None:
            for n in ast.walk(f.ast):
                if isinstance(n, ast.ExceptHandler) and _large(n) and _silencieux(n) and not _commentee(f, n.lineno, n.end_lineno or n.lineno):
                    quoi = "except:" if n.type is None else f"except {ast.unparse(n.type)}:"
                    elements.append((f.chemin, n.lineno, f"{quoi} pass"))
        elif f.chemin.endswith(code.EXTENSIONS_JS):
            propre = code.nettoyer_js(f.texte)
            for m in CATCH_VIDE.finditer(propre):
                brut = f.texte[m.start():m.end()]
                if "//" in brut or "/*" in brut:
                    continue
                elements.append((f.chemin, f.ligne_de(m.start()), " ".join(m.group(0).split())[:40]))
    yield from resumer(S07, elements, f"{pluriel(len(elements), 'erreur')} avalée{'s' if len(elements) > 1 else ''} sans trace",
                       confiance=Confiance.SURE)


S07 = Regle(
    id="S07", titre="Erreurs avalées en silence (catch {} vide, except: pass)", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="except:, except Exception: suivis de pass ou ... ; catch {} vide ; .catch(() => {})",
    conditions="code de l'application ; un commentaire dans le bloc indique un silence voulu ; except ImportError et exceptions précises tolérés",
    correctif="journaliser ou remonter l'erreur",
    exemple_vulnerable=_ex.projet({"cache.py": '"""Cache disque."""\n\nfrom pathlib import Path\n\n\ndef vider(dossier: Path) -> None:\n'
                                   '    """Supprime les fichiers du cache."""\n    for f in dossier.glob("*.json"):\n        try:\n'
                                   '            f.unlink()\n        except Exception:\n            pass\n\n\n'
                                   'if __name__ == "__main__":\n    vider(Path(".cache"))\n'}),
    exemple_sain=_ex.projet({"cache.py": '"""Cache disque."""\n\nimport logging\nfrom pathlib import Path\n\njournal = logging.getLogger(__name__)\n\n\ndef vider(dossier: Path) -> None:\n'
                             '    """Supprime les fichiers du cache."""\n    for f in dossier.glob("*.json"):\n        try:\n'
                             '            f.unlink()\n        except OSError as e:\n            journal.warning("cache : %s non supprimé (%s)", f, e)\n\n\n'
                             'if __name__ == "__main__":\n    vider(Path(".cache"))\n'}),
    detecter=detecter_s07, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# S08 · Migration sans retour arrière
# ---------------------------------------------------------------------------


def _fonction(arbre: ast.Module, nom: str) -> ast.FunctionDef | None:
    return next((n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == nom), None)


def _vide(fonction: ast.FunctionDef) -> bool:
    corps = [n for n in fonction.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str))]
    return all(isinstance(n, ast.Pass) or (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)) for n in corps)


MIGRATION_JS = re.compile(r"(^|/)migrations?/")
UP_JS = re.compile(r"(exports\.up\b|export\s+(?:async\s+)?function\s+up\b|export\s+const\s+up\b|\bup\s*:\s*(?:async\s*)?(?:function|\())")
DOWN_JS = re.compile(r"(exports\.down\b|export\s+(?:async\s+)?function\s+down\b|export\s+const\s+down\b|\bdown\s*:)")


def detecter_s08(projet: Projet) -> Iterable[Constat]:
    elements = []
    for f in projet.fichiers:
        if f.est_python and f.ast is not None and isinstance(f.ast, ast.Module):
            haut = _fonction(f.ast, "upgrade")
            if haut is not None and re.search(r"\b(alembic|op)\b", f.texte):
                bas = _fonction(f.ast, "downgrade")
                if bas is None:
                    elements.append((f.chemin, haut.lineno, "migration Alembic sans downgrade"))
                elif _vide(bas) and not _vide(haut) and not _commentee(f, bas.lineno, bas.end_lineno or bas.lineno):
                    elements.append((f.chemin, bas.lineno, "downgrade vide"))
            if "migrations.RunPython(" in f.texte:
                for n in ast.walk(f.ast):
                    if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "RunPython"
                            and len(n.args) < 2 and not any(k.arg == "reverse_code" for k in n.keywords)):
                        elements.append((f.chemin, n.lineno, "RunPython sans reverse_code"))
        elif f.chemin.endswith(code.EXTENSIONS_JS) and MIGRATION_JS.search(f.chemin) and not est_test(f.chemin):
            propre = code.nettoyer_js(f.texte)
            m = UP_JS.search(propre)
            if m and not DOWN_JS.search(propre):
                elements.append((f.chemin, f.ligne_de(m.start()), "migration sans down"))
    yield from resumer(S08, elements, f"{pluriel(len(elements), 'migration')} sans retour arrière", confiance=Confiance.SURE)


MIGRATION = '''"""Crée la table des clients."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table("clients", sa.Column("id", sa.Integer, primary_key=True), sa.Column("nom", sa.String(100)))


def downgrade() -> None:
'''

S08 = Regle(
    id="S08", titre="Migration de base sans retour arrière possible", gravite=Gravite.MOYENNE, owasp=(), methode="R",
    motif="Alembic sans downgrade ou avec un downgrade vide ; Django RunPython sans reverse_code ; migrations knex ou Sequelize sans down",
    conditions="fichiers de migration ; Prisma et les migrations SQL de Supabase n'ont pas de retour arrière par conception",
    correctif="écrire la migration inverse",
    exemple_vulnerable=_ex.projet({"migrations/versions/0001_clients.py": MIGRATION + "    pass\n"}),
    exemple_sain=_ex.projet({"migrations/versions/0001_clients.py": MIGRATION + '    op.drop_table("clients")\n'}),
    detecter=detecter_s08, portee="projet", phase=2,
)


# ---------------------------------------------------------------------------
# S11 · Réponse du modèle utilisée sans validation de format
# ---------------------------------------------------------------------------


def detecter_s11(projet: Projet) -> Iterable[Constat]:
    elements = [(c.chemin, c.ligne, c.message) for f in cibles(projet) if appel_modele(f) is not None for c in D03.detecter(f)]
    if not elements:
        return
    if (projet.racine / ".ikerle").is_dir():
        # Règle de Sendo : ce qu'Ikerle signale déjà (D03) n'est pas signalé une seconde fois.
        mesurer(projet).journal.notes.append(
            f"S11 : {pluriel(len(elements), 'réponse')} du modèle sans validation, déjà dans le rapport d'Ikerle (D03)")
        return
    yield from resumer(S11, elements, f"{pluriel(len(elements), 'réponse')} du modèle utilisée{'s' if len(elements) > 1 else ''} "
                       "sans validation de format", confiance=Confiance.A_VERIFIER)


DEVIS_IA = '''"""Devis rédigé par le modèle."""

import os

import anthropic
{import_}
client = anthropic.Anthropic()
{classe}

def devis(demande: str) -> {type_}:
    """Devis structuré pour une demande de client."""
    rep = client.messages.create(model=os.environ["MODELE"], max_tokens=300, messages=[{{"role": "user", "content": demande}}])
    return {lecture}


if __name__ == "__main__":
    print(devis("réfection d'un toit"))
'''

S11 = Regle(
    id="S11", titre="Réponse du modèle utilisée sans validation de format (Zod, Pydantic)", gravite=Gravite.ELEVEE, owasp=(), methode="R+IA",
    motif="JSON.parse ou json.loads sur une réponse de modèle sans zod, pydantic, jsonschema ni response_format (détection D03 d'Ikerle)",
    conditions="fichiers qui appellent un modèle ; si Ikerle vérifie déjà le projet (.ikerle/), une note remplace le constat",
    correctif="valider la réponse avec un schéma (zod, pydantic) et rejeter le reste",
    exemple_vulnerable=_ex.projet({"devis.py": DEVIS_IA.format(import_="import json\n", classe="", type_="dict",
                                                               lecture="json.loads(rep.content[0].text)")}),
    exemple_sain=_ex.projet({"devis.py": DEVIS_IA.format(
        import_="from pydantic import BaseModel\n", type_="Devis", lecture="Devis.model_validate_json(rep.content[0].text)",
        classe='\n\nclass Devis(BaseModel):\n    """Devis attendu du modèle."""\n\n    total: float\n    lignes: list[str]\n\n')}),
    detecter=detecter_s11, portee="projet", phase=2,
)


ACTIVES = [S06, S07, S08, S11]
