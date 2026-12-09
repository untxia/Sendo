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
Sendo · Solide 80/100 · Modifiable 87/100 · Scalable : phase 3 · 6 problèmes (2 élevées, 3 moyennes, 1 faible) · 35 fichiers · 0 token · 3.6 s
Outils : node --test (30 tests, 0 en échec, 3.1 s) · node --check (0.2 s) · couverture 87 % · couverture intégrée à Node
ELEVEE S10 package.json:1 aucune intégration continue : les tests ne tournent que si quelqu'un pense à les lancer → ajouter un workflow .github/workflows/tests.yml qui lance les tests
MOYENNE M09 src/extraction.mjs:107 le modèle est appelé directement depuis 2 fichiers : src/extraction.mjs:107 ; src/proposition.mjs:52 → un seul point d'appel (ia/client), le modèle choisi dans la configuration [à vérifier]
…
! S05 partielle : aucun ESLint configuré, seule la syntaxe JavaScript est vérifiée ; pour la mesure complète : npm i -D eslint @eslint/js, puis un eslint.config.js
```

## Outils lancés

Sendo lance les outils déjà installés dans le projet et traduit leurs résultats en un seul rapport. S'il en manque un, il indique la commande d'installation, sans rien installer.

| Besoin | JavaScript, TypeScript | Python |
| --- | --- | --- |
| Tests | Vitest, Jest ou node --test | pytest, sinon unittest |
| Couverture | Vitest, Jest ou Node intégré | coverage.py, sinon couverture de secours de Sendo |
| Typage | tsc (si tsconfig.json) | mypy (si configuré), annotations des fonctions publiques |
| Linter | ESLint, sinon node --check (syntaxe) | ruff, sinon linter de secours (syntaxe, imports inutilisés, == None) |

Les vérifications « Modifiable » (longueur, complexité, doublons, code mort, imports circulaires, valeurs en dur, prompts, appels IA, couches, documentation, noms) sont mesurées par Sendo lui-même, sans outil à installer. La complexité Python donne les mêmes chiffres que ruff C901 ; en JavaScript la mesure est approchée et marquée « à vérifier ».

## Réglages : `.sendo.json`

```json
{
  "echec_sur": "critique",
  "seuils": {
    "couverture": 60, "any_max": 10, "annotations_min": 80,
    "fonction_max_lignes": 50, "fichier_max_lignes": 400,
    "complexite_max": 10, "complexite_elevee": 20, "duplication_max": 5
  },
  "parties_critiques": ["src/paiement/**", "src/auth/**"],
  "delai_outil": 300,
  "exclure": ["generated/"],
  "ignorer": [{ "regle": "S04", "fichier": "src/ancien.py", "raison": "réécriture prévue", "expire": "2027-03-01" }]
}
```

Un cas justifié s'ignore aussi dans le code : `# sendo: ignore[S05] raison`. Sans raison, l'ignore est refusé.

## Notes

Trois notes sur 100, une par promesse, avec le barème d'Ikerle : critique −25, élevée −10, moyenne −4, faible −1. Une promesse dont aucune vérification n'est encore active est marquée « phase N » au lieu d'une note. Objectif avant une mise en ligne : 80 ou plus sur chaque note.

Rapports, historique des notes et journal restent dans `.sendo/`, ignoré par git.
