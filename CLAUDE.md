# Sendo

Vérifie que le code de mes projets est solide, modifiable à souhait et scalable. Le cahier des charges complet est dans `docs/CAHIER-DES-CHARGES.md` : le relire avant toute nouvelle phase.

## État

- Phase 1 (socle) livrée : adaptateurs pytest, unittest, coverage.py, ruff, mypy, Vitest, Jest, node --test, ESLint, tsc, node --check ; vérifications S01 à S05 ; rapport court, Markdown et JSON ; `sendo demo`.
- Phase 2 (Modifiable à souhait) livrée : M01 à M12 et S06 à S11, mesurés par Sendo lui-même (`code.py`, `imports.py`, `doublons.py`) : Python par `ast`, JavaScript et TypeScript après avoir vidé commentaires et chaînes (« à vérifier »). La complexité Python donne les mêmes chiffres que ruff C901 ; une mesure JavaScript, approchée, ne rend jamais un constat élevé à elle seule.
- Phase 3 (Scalable) livrée : C01 à C08 et C10 (`regles/base.py`, `serveur.py`, `agents.py`, `cout_ia.py`). Les index manquants sont prouvés par le plan SQLite (`sql.py` : schéma recréé en mémoire, `EXPLAIN QUERY PLAN`, index hypothétique). Le coût par requête est estimé par `couts.py` avec les prix datés de `tarifs.json` (à mettre à jour à chaque changement de prix).
- Phase 4 (agents et charge) livrée : S12 et C09 (`regles/rejeux.py`) lisent les passages enregistrés dans `.sendo/` ; `sendo evals` (`evals.py`, jugement sans IA dans `juges.py`), `sendo charge` (`charge.py` : k6 ou mesure de secours, localhost ou préproduction déclarée seulement), `sendo verifie --ia` (`revue.py`, triage partagé `ikerle/triage_ia.py`). Prompt du juge : `sendo/prompts/juge-libre.md`.
- Phase 5 (liens et tendance) livrée : `sendo dette` (`dette.py` : dernière mesure de chaque mois, alertes de baisse, note de sécurité d'Ikerle à côté), tendance écrite dans `.sendo/dernier-rapport.json`, `sendo rapport --dernier` (relu sans rien relancer) pour Proba, Begirale, Hargin et Froga. Zaindari lit `.sendo/` et `.ikerle/dernier-rapport.json` pour afficher les notes.
- `sendo init` (hors des cinq phases, validé) : `demarrage.py` devine le type (agent, saas, vitrine, prototype : `mesures.TYPES_PROJET`) et propose `.sendo.json`, `evals/`, le workflow des tests et une section de CLAUDE.md, par le plan commun `ikerle/installation.py` (montré d'abord, `--appliquer`, jamais d'écrasement). Le type change S12 (evals obligatoires pour un agent), C09 (pas de charge attendue pour une vitrine ou un prototype) et le code de sortie (prototype : critique seulement).
- Projets en sous-dossiers (27/12/2026) : `sous_dossiers.py` lance les tests, ESLint et tsc dans le dossier de chaque `package.json` (« server/ »), et pytest dans celui du `pyproject.toml` (« apps/api/ »). La racine reste prioritaire quand elle a son propre lanceur.
- Pas encore construite : `sendo corrige` (plan de refactorisation sans toucher au code, à décider).
- Ne pas commencer une phase avant que la précédente ait passé sa porte et que je l'aie validée.

## Règles de construction

- Python 3.11 ou plus récent, bibliothèque standard uniquement (le test `test_bibliotheque_standard_seulement` le vérifie). Windows, WSL, Linux et GitHub Actions.
- Ne jamais recopier le code d'Ikerle : importer `ikerle.moteur`, `ikerle.rapport`, `ikerle.modeles`. Si le moteur doit changer, le changer dans `../ikerle` (avec ses tests) et passer par `Profil`.
- Outils gratuits d'abord, 0 token. L'IA reste une option (`--ia` : Ollama puis Haiku), avec cache et budget, par le triage d'Ikerle.
- Sendo n'installe rien : un outil absent donne une ligne « non mesurée » avec la commande à lancer.
- Sendo ne modifie jamais un projet vérifié : pas de `__pycache__` (PYTHONDONTWRITEBYTECODE), caches de pytest, ruff et mypy désactivés ou dans un dossier temporaire, outils JavaScript pris dans `node_modules/.bin` et jamais via npx. Il écrit seulement dans `.sendo/`, qui contient son propre `.gitignore`. Le test `test_verifier_ne_modifie_pas_le_projet` le vérifie.
- Un outil manquant ne doit jamais donner une bonne note par défaut : le signaler (« non mesurée » ou « partielle »).
- Le test de charge ne vise que localhost ou une préproduction déclarée ; la production d'un client seulement avec son accord écrit (`charge.cible_autorisee`, testé).
- Messages, rapports et commentaires en français.

## Ajouter une vérification

Chaque vérification est un `Regle` d'Ikerle dans `sendo/regles/` (`solide.py`, `robustesse.py`, `livraison.py`, `modifiable.py`, `conception.py`), avec `portee="projet"`, un exemple fragile et un exemple sain. Les exemples partent du projet sain commun de `regles/_exemples.py` (code testé, README, CLAUDE.md, CI, `.sendo.json`) : un exemple sain ne doit déclencher aucune vérification, sinon la démo échoue.

Les outils se lancent une seule fois par vérification, dans `sendo/mesures.py` ; les règles lisent `mesurer(projet)`. Une règle produit un seul constat qui regroupe tous ses cas (`_commun.resumer`) : la note ne s'effondre pas sur un gros projet.

Avant de livrer une vérification : la lancer sur langile, Ikerle et Sendo, et lire chaque constat. Aucune fausse alerte élevée n'est acceptée ; un fichier qui ne fait que citer un motif (expression régulière, exemple) ne doit pas déclencher la règle qui cherche ce motif.

## Commandes utiles

```bash
pip install -e ../ikerle && pip install -e .   # ou lancer depuis ce dossier : le dossier ikerle voisin est trouvé seul
python -m unittest discover -s tests -t .      # tests (Python 3.11+)
python -m sendo demo                           # porte de la phase en cours
python -m sendo verifie ../langile             # rapport court, 0 token
python -m sendo regles --toutes                # catalogue des 34 vérifications
```
