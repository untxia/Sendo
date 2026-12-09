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
sendo init chemin/du/projet                  # démarrage : type, réglages, evals/, CI, consignes (montré d'abord)
sendo verifie chemin/du/projet               # rapport court, 0 token
sendo verifie --changed                      # au commit : linter et types des fichiers modifiés
sendo verifie --format markdown --sortie rapport.md
sendo verifie --echec-sur critique           # code de sortie 1 si un problème critique est ouvert
sendo verifie --ia ollama --budget 20000     # revue IA des cas « à vérifier » (Ollama, Haiku en secours)
sendo evals [agent]                          # rejoue les questions de référence d'un agent, jugées sans IA
sendo charge --url http://localhost:3000     # test de charge, en local ou en préproduction
sendo dette [projets ou dossier parent]      # évolution des notes, alerte si un projet se dégrade
sendo rapport --dernier                      # dernier rapport enregistré, sans rien relancer (pour les agents)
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

## Agents et charge (phase 4)

`sendo verifie` ne fait jamais tourner le projet : il lit le dernier passage de `sendo evals` et de `sendo charge` dans `.sendo/` (S12, C09). Sans passage, il écrit une ligne « non mesurée » avec la commande à lancer.

### Questions de référence : `sendo evals`

Chaque agent a son fichier `evals/<agent>.jsonl` (suivi par git), une ligne par question. Modèle : `sendo evals --exemple`.

```json
{"id": "carrelage", "question": "Prix de la pose de carrelage ?", "entree": {"page": "…"}, "contient": ["re:\\d+ à \\d+ €", "m²"],
 "interdit": ["re:https?://"], "schema": {"type": "object", "required": ["gardees"]}, "max_ms": 180000}
```

Jugé par règles, sans IA : `schema` (format JSON), `contient` et `contient_un` (sans casse ni accents ; `re:` pour une expression régulière), `interdit`, `outil` (nom et paramètres attendus), `refuse` (refus attendu), `max_jetons`, `max_ms`. Seul `libre` demande l'IA, avec `--ia` (cache et budget du triage d'Ikerle).

L'agent s'interroge par une commande (la question en JSON sur l'entrée standard, la réponse sur la sortie) ou par une URL locale :

```json
"agents": { "extraction": { "commande": ["node", "evals/lancer.mjs"], "suivre": ["src/extraction.mjs", "prompts/*"], "delai": 600 } }
```

La réponse peut être du texte, du JSON, ou `{"reponse": …, "outils": [{"nom", "parametres"}], "jetons": n, "refus": true}`. `--reponses fichier.jsonl` juge des réponses enregistrées sans interroger l'agent. Sendo garde l'empreinte des fichiers listés dans `suivre` (par défaut : ceux qui appellent un modèle, `prompts/` et les questions) : si l'un change, S12 demande de rejouer.

### Test de charge : `sendo charge`

k6 s'il est installé, sinon une mesure de secours de Sendo (sans rien installer). La cible est toujours `localhost` ou une préproduction déclarée ; la production d'un client seulement avec son accord écrit, rangé dans le projet.

```json
"charge": {
  "preproduction": ["preprod.client.fr"],
  "production": { "hote": "client.fr", "accord_ecrit": "docs/accord-test-de-charge.pdf" },
  "chemins": ["/", "/api/prix?limite=50"],
  "entetes": { "Authorization": "Bearer ${MA_CLE}" }
}
```

`${MA_CLE}` est lu dans l'environnement : aucune clé dans un fichier. Les refus 429 d'une limite de débit sont comptés à part ; `--debit 1.8` teste à un rythme donné (requêtes par seconde), sous la limite. Seuils : `charge_p95_ms` (500) et `charge_erreurs_pct` (1).

### Revue IA économe : `--ia`

`sendo verifie --ia ollama --budget 20000` relit seulement les cas « à vérifier », avec quelques lignes autour de chacun, jamais tout le dépôt. Ollama d'abord (0 €), Haiku seulement si Ollama est indisponible et que `ANTHROPIC_API_KEY` est définie. Les secrets sont masqués avec le filtre d'Ikerle avant l'envoi ; un extrait déjà jugé vient du cache (`.sendo/cache-ia.json`) : un deuxième passage identique coûte 0 token. Un cas écarté par l'IA reste visible dans le rapport (ligne `~`).

## Démarrer un projet : `sendo init`

`sendo init` devine le type du projet et montre ce qu'il créerait ; il n'écrit rien sans `--appliquer` et n'écrase jamais un fichier.

| Type | Deviné quand | Effet |
| --- | --- | --- |
| `agent` | le code appelle un modèle | questions de référence obligatoires : sans `evals/`, S12 devient un problème élevé |
| `saas` | serveur ou base de données importée | seuils complets ; test de charge attendu (C09 « non mesurée » sinon) |
| `vitrine` | pages HTML sans serveur ni base | pas de test de charge attendu |
| `prototype` | rien de tout cela | `sendo verifie` n'échoue que sur un problème critique |

Fichiers proposés :
- `.sendo.json` avec le type ;
- `evals/LISEZMOI.md` pour un agent ;
- `.github/workflows/tests.yml`, qui lance les tests du projet à chaque push (script « test » du package.json, sinon node --test ; pytest ou unittest pour Python). Il n'est proposé que si aucune intégration continue n'existe ;
- une section « Sendo » ajoutée à la fin de `CLAUDE.md`.

Avec `--appliquer`, une première mesure suit. Le type se change avec `--type`. Si `.sendo.json` existe déjà, il n'est pas modifié : Sendo indique la ligne à ajouter. La skill Claude Code n'est pas installée : Sendo donne la commande.

## Dette et liens (phase 5)

Chaque `sendo verifie` ajoute une ligne à `.sendo/historique.jsonl`. `sendo dette` garde la dernière mesure de chaque mois, compare la plus récente à celle du mois précédent (à défaut, à la mesure précédente) et alerte quand :

- une note perd 5 points ou plus (seuil `dette_baisse`) ;
- une promesse n'est plus mesurée (outil absent ou en échec) ;
- des problèmes critiques ou élevés s'ajoutent.

Il signale aussi les notes sous l'objectif de 80 et une dernière mesure de plus d'un mois. La note de sécurité d'Ikerle (`.ikerle/historique.jsonl`) s'affiche à côté, sans changer celle de Sendo.

```text
Sendo dette · boutique · 3 mesures du 28/10/2026 au 02/12/2026 · se dégrade
  mois      note      Solide  Modifiable    Scalable  bloquants
  2026-10    90          92          95          90          0
  2026-11    90          90          93          90          0
  2026-12    81          90          81          90          1
  Depuis 2026-11 : solide =, modifiable −12, scalable =
! Modifiable baisse de 12 points depuis 2026-11 (93 → 81)
! 1 problème critique ou élevé de plus depuis 2026-11
```

`sendo dette ~/projets` fait le bilan de tous les projets qui ont un historique (deux niveaux de dossiers) ; `--echec-si-baisse` rend le code 1 pour un bilan mensuel automatique. La tendance est aussi écrite dans `.sendo/dernier-rapport.json` (clé `tendance`) : Zaindari y lit les notes et leur évolution.

Proba, Begirale, Hargin et Froga (agents de Buruzagi) lisent `sendo rapport --dernier` avant le code : une ligne par problème, rien n'est relancé.

## Réglages : `.sendo.json`

```json
{
  "echec_sur": "critique",
  "seuils": {
    "couverture": 60, "any_max": 10, "annotations_min": 80,
    "fonction_max_lignes": 50, "fichier_max_lignes": 400,
    "complexite_max": 10, "complexite_elevee": 20, "duplication_max": 5,
    "fichier_lourd_ko": 500, "charge_p95_ms": 500, "charge_erreurs_pct": 1, "dette_baisse": 5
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
