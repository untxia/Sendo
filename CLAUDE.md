# Sendo

Vérifie que le code de mes projets est solide, modifiable à souhait et scalable. Le cahier des charges complet est dans `docs/CAHIER-DES-CHARGES.md` : le relire avant toute nouvelle phase.

## État

- Phase 1 (socle) livrée : adaptateurs pytest, unittest, coverage.py, ruff, mypy, Vitest, Jest, node --test, ESLint, tsc, node --check ; vérifications S01 à S05 ; rapport court, Markdown et JSON ; `sendo demo`.
- Phases suivantes : 2 Modifiable (M01 à M12, plus S06 à S11 que le cahier ne place pas), 3 Scalable (C01 à C08, C10), 4 agents et charge (S12, C09, revue IA), 5 dette et liens avec Buruzagi et Zaindari.
- Ne pas commencer une phase avant que la précédente ait passé sa porte et que je l'aie validée.

## Règles de construction

- Python 3.11 ou plus récent, bibliothèque standard uniquement (le test `test_bibliotheque_standard_seulement` le vérifie). Windows, WSL, Linux et GitHub Actions.
- Ne jamais recopier le code d'Ikerle : importer `ikerle.moteur`, `ikerle.rapport`, `ikerle.modeles`. Si le moteur doit changer, le changer dans `../ikerle` (avec ses tests) et passer par `Profil`.
- Outils gratuits d'abord, 0 token. L'IA viendra en option (Ollama puis Haiku), avec cache et budget, comme Ikerle.
- Sendo n'installe rien : un outil absent donne une ligne « non mesurée » avec la commande à lancer.
- Sendo ne modifie jamais un projet vérifié : pas de `__pycache__` (PYTHONDONTWRITEBYTECODE), caches de pytest, ruff et mypy désactivés ou dans un dossier temporaire, outils JavaScript pris dans `node_modules/.bin` et jamais via npx. Il écrit seulement dans `.sendo/`, qui contient son propre `.gitignore`. Le test `test_verifier_ne_modifie_pas_le_projet` le vérifie.
- Un outil manquant ne doit jamais donner une bonne note par défaut : le signaler (« non mesurée » ou « partielle »).
- Messages, rapports et commentaires en français.

## Ajouter une vérification

Chaque vérification est un `Regle` d'Ikerle dans `sendo/regles/<promesse>.py`, avec `portee="projet"`, un exemple fragile et un exemple sain (petits projets complets). Les outils se lancent une seule fois par vérification, dans `sendo/mesures.py` ; les règles lisent `mesurer(projet)`. Les tests vérifient que l'exemple fragile déclenche la règle et que l'exemple sain ne déclenche rien, avec pytest et avec unittest.

## Commandes utiles

```bash
pip install -e ../ikerle && pip install -e .   # ou lancer depuis ce dossier : le dossier ikerle voisin est trouvé seul
python -m unittest discover -s tests -t .      # tests (Python 3.11+)
python -m sendo demo                           # porte de la phase 1
python -m sendo verifie ../langile             # rapport court, 0 token
python -m sendo regles --toutes                # catalogue des 34 vérifications
```
