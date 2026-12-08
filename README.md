# Sendo

Sendo (« solide » en basque) mesure, sans dépenser de tokens, si le code d'un projet tient trois promesses, puis dit quoi corriger en premier :

- **Solide** : il ne se casse pas quand on le modifie ou quand un service ne répond pas.
- **Modifiable à souhait** : on peut changer une fonction, un modèle IA ou un prompt sans tout réécrire.
- **Scalable** : il tient quand le nombre d'utilisateurs, de données ou d'appels IA grandit.

C'est le jumeau d'Ikerle : même moteur, même format de rapport. Il détecte, explique et propose ; il ne modifie rien.

## Installation

Sendo a besoin du dossier `ikerle` à côté de lui.

```bash
git clone https://github.com/untxia/ikerle
git clone https://github.com/untxia/sendo
cd sendo
pip install -e ../ikerle
pip install -e .
sendo demo
```

Sans installation, `python -m sendo` fonctionne aussi depuis le dossier `sendo` : il trouve `../ikerle` tout seul.

## Utilisation

```bash
sendo verifie chemin/du/projet               # rapport court, 0 token
sendo verifie --changed                      # au commit : linter et types des fichiers modifiés
sendo verifie --format markdown --sortie rapport.md
sendo verifie --echec-sur critique           # code de sortie 1 si un problème critique est ouvert
sendo regles --toutes                        # les 34 vérifications et leur phase
```

Exemple de rapport court :

```text
Sendo · Solide 75/100 · Modifiable : phase 2 · Scalable : phase 3 · 1 problème (1 critique) · 2 fichiers · 0 token · 0.5 s
Outils : pytest + coverage.py (1 test, 1 en échec, 0.5 s) · ruff (0.0 s) · couverture 100 % · coverage.py
CRITIQUE S02 tests/test_calcul.py:7 1 test sur 1 en échec (pytest) : test_doubler (tests/test_calcul.py:7) AssertionError: 4 != 5 → réparer le code ou le test avant toute fusion
```

## Outils lancés

Sendo lance les outils déjà installés dans le projet et traduit leurs résultats en un seul rapport. S'il en manque un, il indique la commande d'installation, sans rien installer.

| Besoin | JavaScript, TypeScript | Python |
| --- | --- | --- |
| Tests | Vitest, Jest ou node --test | pytest, sinon unittest |
| Couverture | Vitest, Jest ou Node intégré | coverage.py, sinon couverture de secours de Sendo |
| Typage | tsc (si tsconfig.json) | mypy (si configuré), annotations des fonctions publiques |
| Linter | ESLint, sinon node --check (syntaxe) | ruff, sinon linter de secours (syntaxe, imports inutilisés, == None) |

## Réglages : `.sendo.json`

```json
{
  "echec_sur": "critique",
  "seuils": { "couverture": 60, "any_max": 10, "annotations_min": 80 },
  "parties_critiques": ["src/paiement/**", "src/auth/**"],
  "delai_outil": 300,
  "exclure": ["generated/"],
  "ignorer": [{ "regle": "S04", "fichier": "src/ancien.py", "raison": "réécrit en phase 2", "expire": "2027-03-01" }]
}
```

Un cas justifié s'ignore aussi dans le code : `# sendo: ignore[S05] raison`. Sans raison, l'ignore est refusé.

## Notes

Trois notes sur 100, une par promesse, avec le barème d'Ikerle : critique −25, élevée −10, moyenne −4, faible −1. Une promesse dont aucune vérification n'est encore active est marquée « phase N » au lieu d'une note. Objectif avant une mise en ligne : 80 ou plus sur chaque note.

Rapports, historique des notes et journal restent dans `.sendo/`, ignoré par git.
