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
Sendo · Solide 80/100 · Modifiable 87/100 · Scalable 88/100 · 9 problèmes (2 élevées, 6 moyennes, 1 faible) · 35 fichiers · 0 token · 3.7 s
Outils : node --test (30 tests, 0 en échec, 3.1 s) · node --check (0.2 s) · couverture 87 % · couverture intégrée à Node
Coût par requête (estimation, tarifs du 3 novembre 2026) :
  src/extraction.mjs:107 · qwen3:8b (Ollama) · entrée ~231 jetons fixes + contenu variable (plafond num_ctx 16 384) · sortie ≤ 2 048 · 0 $ (modèle local)
ELEVEE S10 package.json:1 aucune intégration continue : les tests ne tournent que si quelqu'un pense à les lancer → ajouter un workflow .github/workflows/tests.yml qui lance les tests
MOYENNE C02 src/cli.mjs:120 3 index manquants (plan SQLite : la table est lue en entier) : sources.traitee_le → CREATE INDEX idx_sources_traitee_le ON sources (traitee_le); (src/cli.mjs:120) ; … → migration qui crée l'index proposé
MOYENNE C10 src/proposition.mjs:82 1 prompt qui grossit avec les données : « catalogue » (lu sans limite) part dans le prompt (src/proposition.mjs:82) → limiter le contexte envoyé (recherche ciblée, LIMIT, résumé) [à vérifier]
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

## Scalable : index et coût par requête

Les vérifications « Scalable » (C01 à C08, C10) lisent le code sans le lancer ni toucher à la base.

- **Index manquants (C02)** : Sendo lit le schéma (fichiers `.sql`, `CREATE TABLE` dans le code, syntaxe Postgres comprise), le recrée dans une base SQLite en mémoire, puis demande à SQLite le plan de chaque requête trouvée (SQL brut ou chaîne Supabase `.from().eq()`). Un index n'est proposé que si le plan prouve qu'il évite de lire toute la table. Le correctif donne le `CREATE INDEX` à mettre dans une migration.
- **Lectures en boucle (C01), listes sans limite (C03), état global du serveur (C04), fichiers lourds servis (C08)**.
- **Agents (C05 à C07)** : tâche longue dans la requête HTTP, historique envoyé en entier, appels au modèle en série.
- **Coût par requête (C10)** : pour chaque appel au modèle, Sendo estime les jetons fixes du prompt (4 caractères par jeton), le plafond de sortie et le prix d'après `sendo/tarifs.json` (dollars par million de jetons, datés). Ollama compte pour 0 $. Un prompt qui grossit avec la base (résultat sans LIMIT envoyé au modèle) est signalé. Les tarifs se remplacent dans `.sendo.json` : `"tarifs": {"mon-modele": [entree, sortie]}`.

## Réglages : `.sendo.json`

```json
{
  "echec_sur": "critique",
  "seuils": {
    "couverture": 60, "any_max": 10, "annotations_min": 80,
    "fonction_max_lignes": 50, "fichier_max_lignes": 400,
    "complexite_max": 10, "complexite_elevee": 20, "duplication_max": 5,
    "fichier_lourd_ko": 500
  },
  "parties_critiques": ["src/paiement/**", "src/auth/**"],
  "delai_outil": 300,
  "tarifs": { "claude-haiku-5-5": [0.1, 0.5] },
  "exclure": ["generated/"],
  "ignorer": [{ "regle": "S04", "fichier": "src/ancien.py", "raison": "réécriture prévue", "expire": "2027-03-01" }]
}
```

Un cas justifié s'ignore aussi dans le code : `# sendo: ignore[S05] raison`. Sans raison, l'ignore est refusé.

## Notes

Trois notes sur 100, une par promesse, avec le barème d'Ikerle : critique −25, élevée −10, moyenne −4, faible −1. Une promesse dont aucune vérification n'est encore active est marquée « phase N » au lieu d'une note. Objectif avant une mise en ligne : 80 ou plus sur chaque note.

Rapports, historique des notes et journal restent dans `.sendo/`, ignoré par git.
