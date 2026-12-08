# Sendo : vérifier que mon code est solide, modifiable à souhait et scalable

Version du 2026-12-09, exportée du document Claude « Sendo ».

## Mission

Sendo mesure, sans dépenser de tokens, si le code de chaque projet tient trois promesses, puis propose quoi corriger en premier.

- **Solide :** il ne se casse pas quand on le modifie ou quand un service ne répond pas.
- **Modifiable à souhait :** on peut changer une fonction, un modèle IA ou un prompt sans tout réécrire.
- **Scalable :** il tient quand le nombre d'utilisateurs, de données ou d'appels IA grandit.

Nom de code : **Sendo** (« solide » en basque), commande `sendo`. C'est un instrument de mesure, jumeau d'Ikerle et construit sur le même moteur. Il détecte, explique et propose ; rien n'est modifié sans ma validation.

## Rôle face aux autres agents

Sendo mesure ; Proba, Begirale, Hargin et Froga gardent leur rôle, mais lisent son rapport au lieu de relire tout le code.

```text
Ikerle (même moteur, même cache) ──moteur──▶ Sendo, le mesureur ──JSON──▶ Zaindari (affiche les trois notes)
                                            (outils gratuits : 0 token,
                                             questions de référence,
                                             trois notes sur 100)
                                                   │ rapport court
                 ┌───────────────┬────────────────┼────────────────┐
                 ▼               ▼                ▼                ▼
               Proba          Begirale          Hargin           Froga
          écrit les tests   relit le code  revoit l'architecture  preuve au client
```

Ikerle et Sendo partagent le même moteur : deux outils, une seule base de code à maintenir. Zaindari affiche leurs notes côte à côte.

## Périmètre

Sendo vérifie tous mes projets (agents IA, applis, SaaS, sites, logiciels, jeux) sur six couches.

| Couche | Ce qu'il examine |
| --- | --- |
| Code | taille, complexité, doublons, code mort, découpage en modules |
| Tests | présence, résultat, couverture des parties critiques, intégration continue |
| Types et lint | typage strict, erreurs signalées par les outils |
| Agents IA | prompts versionnés, modèle remplaçable, questions de référence, coût par requête |
| Base de données | index, pagination, requêtes en boucle, migrations réversibles |
| Montée en charge | état gardé en mémoire, tâches longues, temps de réponse sous charge |

Hors périmètre :

- la sécurité, qui reste le rôle d'Ikerle et de Zaindari ;
- l'écriture des tests, qui reste le rôle de Proba ;
- un test de charge sur la production d'un client sans son accord écrit ;
- toute modification sans ma validation.

## Les missions

Sendo enchaîne six missions, presque toutes à 0 token.

1. **Lancer les outils gratuits et réunir leurs résultats.** Linter, typage, tests, couverture, doublons, code mort, dépendances circulaires : un seul rapport au lieu de dix sorties différentes.
2. **Appliquer ses propres règles.** Ce que les outils ne voient pas : prompts dans le code, modèle IA appelé à plusieurs endroits, état gardé en mémoire, historique sans limite, requêtes sans pagination.
3. **Rejouer les questions de référence des agents.** À chaque changement de prompt ou de modèle, il vérifie que l'agent répond toujours comme prévu.
4. **Tester la montée en charge.** Avant une mise en ligne, en local ou en préproduction : temps de réponse et erreurs quand beaucoup d'utilisateurs arrivent en même temps.
5. **Suivre la dette dans le temps.** Il garde l'historique des notes et alerte si un projet se dégrade d'un mois à l'autre.
6. **Proposer les corrections.** Pour chaque problème : explication en une phrase, refactorisation proposée, preuve que les tests passent toujours après.

## Catalogue des vérifications

Sendo démarre avec 34 vérifications, réparties entre les trois promesses. Les seuils indiqués sont des valeurs de départ, réglables par projet.

Méthode : **O** = outil gratuit existant · **R** = règle de Sendo, 0 token · **R+IA** = règle, puis IA seulement si le cas est douteux · **E** = questions de référence · **C** = test de charge.

### S. Solide : ça ne se casse pas

| ID | Vérification | Gravité | Méthode |
| --- | --- | --- | --- |
| S01 | Aucun test, ou dossier de tests vide | Élevée | O |
| S02 | Tests qui échouent | Critique | O |
| S03 | Couverture des parties critiques sous 60 % | Élevée | O |
| S04 | Typage faible : TypeScript sans mode strict, `any` nombreux, Python sans annotations sur les fonctions publiques | Moyenne | O |
| S05 | Erreurs signalées par le linter | Moyenne | O |
| S06 | Appel IA ou API sans gestion d'erreur, délai maximal ni nouvelle tentative | Élevée | R+IA |
| S07 | Erreurs avalées en silence (`catch {}` vide, `except: pass`) | Moyenne | R |
| S08 | Migration de base sans retour arrière possible | Moyenne | R |
| S09 | Fichier de verrouillage des dépendances absent ou désynchronisé | Moyenne | R |
| S10 | Aucune intégration continue qui lance les tests à chaque push | Élevée | R |
| S11 | Réponse du modèle utilisée sans validation de format (Zod, Pydantic) | Élevée | R+IA |
| S12 | Questions de référence de l'agent en échec après un changement de prompt ou de modèle | Élevée | E |

### M. Modifiable à souhait

| ID | Vérification | Gravité | Méthode |
| --- | --- | --- | --- |
| M01 | Fonction de plus de 50 lignes | Faible | O |
| M02 | Fichier de plus de 400 lignes | Moyenne | R |
| M03 | Complexité trop forte : au-dessus de 10 (moyenne), de 20 (élevée) | Moyenne ou Élevée | O |
| M04 | Code dupliqué au-delà de 5 % du projet | Moyenne | O |
| M05 | Code mort : fichiers, exports ou dépendances inutilisés | Faible | O |
| M06 | Dépendances circulaires entre modules | Élevée | O |
| M07 | Valeurs en dur (URL, prix, seuils, noms de modèles) au lieu d'une configuration | Moyenne | R |
| M08 | Prompts écrits au milieu du code au lieu de fichiers versionnés | Moyenne | R |
| M09 | Fournisseur IA appelé à plusieurs endroits : changer de modèle oblige à tout modifier | Moyenne | R |
| M10 | Couches mélangées : accès à la base de données depuis les composants d'interface | Moyenne | R+IA |
| M11 | README ou `CLAUDE.md` absent, ou qui cite des commandes qui n'existent plus | Faible | R |
| M12 | Conventions de nommage mélangées dans un même projet | Faible | O |

### C. Scalable : ça tient la charge

| ID | Vérification | Gravité | Méthode |
| --- | --- | --- | --- |
| C01 | Requête en base lancée dans une boucle (N+1) | Élevée | R+IA |
| C02 | Colonne filtrée ou jointe sans index | Moyenne | O |
| C03 | Liste renvoyée sans pagination ni limite | Moyenne | R |
| C04 | État gardé en mémoire du serveur (sessions, cache local) qui casse avec plusieurs instances ou en serverless | Élevée | R+IA |
| C05 | Tâche longue (IA, e-mail, import) exécutée pendant la requête au lieu d'une file d'attente | Moyenne | R+IA |
| C06 | Historique de conversation envoyé en entier au modèle, sans limite | Moyenne | R |
| C07 | Appels IA en série qui pourraient être faits en parallèle ou mis en cache | Faible | R+IA |
| C08 | Fichiers lourds servis sans compression ni CDN (en lien avec Berde) | Faible | R |
| C09 | Temps de réponse sous charge au-dessus du seuil fixé pour le projet | Élevée | C |
| C10 | Coût IA par requête qui grossit avec l'usage (tokens estimés par appel) | Moyenne | R |

## Outils gratuits utilisés

Sendo ne réinvente pas ces outils : il détecte ceux qui sont installés dans le projet, les lance et traduit leurs résultats dans un seul rapport.

| Besoin | JavaScript, TypeScript, Svelte | Python |
| --- | --- | --- |
| Tests | Vitest ou Jest, Playwright pour les parcours complets | pytest |
| Couverture | couverture intégrée à Vitest | coverage.py |
| Typage | `tsc --strict` | mypy |
| Linter et complexité | ESLint (règle `complexity`) | ruff (règle C901) |
| Doublons | jscpd | jscpd |
| Code mort | knip | vulture |
| Dépendances circulaires | madge | import-linter |

Pour la base de données : les conseils de performance de Supabase (index manquants, requêtes lentes). Pour la charge : k6, en local ou en préproduction.

Si un outil manque, Sendo indique la commande d'installation ; il n'installe rien sans mon accord.

## Questions de référence des agents IA

Chaque agent a sa liste de questions avec la réponse attendue ; Sendo la rejoue dès qu'un prompt, un modèle ou un outil change.

Chaque agent reçoit un fichier `evals/<agent>.jsonl` : une ligne par question, avec ce que la réponse doit contenir et ce qu'elle ne doit jamais contenir.

| Ce qu'on vérifie | Comment, sans IA quand c'est possible |
| --- | --- |
| Le format | la réponse respecte le schéma JSON attendu |
| Le fond | mots ou valeurs obligatoires présents, mots interdits absents |
| Le bon outil | l'agent appelle l'outil prévu, avec les bons paramètres |
| Les limites | l'agent refuse ce qu'il doit refuser |
| Le coût | tokens et temps de réponse sous le plafond fixé |
| Une réponse libre | IA juge, seulement dans ce cas, avec cache : Ollama d'abord |

Exemple pour Langile : à une question sur le prix de pose d'un carrelage, la réponse doit donner une fourchette en euros par mètre carré et citer au moins une source.

Objectif de départ : 10 à 20 questions par agent, à compléter à chaque bug trouvé.

## Économie de tokens

Une vérification courante coûte 0 token : les mesures viennent d'outils gratuits, l'IA ne relit jamais tout le projet.

1. **Outils gratuits d'abord.** Tests, types, linter, doublons, code mort, dépendances : 0 token.
2. **Seulement ce qui a changé.** Au commit, linter et types sur les fichiers modifiés uniquement.
3. **IA seulement pour les cas douteux et la revue d'architecture.** Elle lit le changement (le diff), jamais tout le dépôt ; Ollama en local d'abord, Haiku en secours, cache et plafond de tokens par passage, comme Ikerle.
4. **Questions de référence jugées par règles.** Schéma, mots obligatoires, outil appelé ; l'IA ne juge que les réponses libres.
5. **Rapport court pour les agents de Buruzagi.** Proba, Begirale, Hargin et Froga lisent une ligne par problème au lieu de relire le code. C'est là que l'économie est la plus grande.

## Quand il intervient

Il suit chaque projet à six moments, du plus rapide au plus complet.

1. **Démarrage d'un projet.** Buruzagi lance `sendo init` : réglages, seuils adaptés au type de projet, dossier `evals/`, intégration continue, première mesure.
2. **À chaque commit.** Linter et types sur les fichiers modifiés, quelques secondes, 0 token.
3. **À chaque push ou pull request.** Tests, couverture, doublons, complexité, dépendances circulaires ; la fusion est bloquée si un test échoue.
4. **À chaque changement de prompt, de modèle ou d'outil d'un agent.** Les questions de référence sont rejouées.
5. **Avant chaque mise en ligne.** Tout, plus le test de charge en préproduction. Feu vert seulement sans problème critique ni élevé ouvert.
6. **Chaque début de mois.** Bilan de tous les dépôts actifs, avec la tendance : le projet s'améliore ou se dégrade.

## Commandes et utilisation

Dans Claude Code, une phrase suffit (« vérifie que le code est solide ») : Buruzagi ou la skill de Sendo choisit la commande.

| Commande | Ce qu'elle fait | Coût en tokens |
| --- | --- | --- |
| `sendo init` | réglages, seuils, dossier `evals/`, intégration continue, skill | 0 |
| `sendo verifie [dossier]` | lance toutes les vérifications sauf la charge | 0 |
| `sendo verifie --changed` | seulement les fichiers modifiés | 0 |
| `sendo verifie --ia ollama --budget 20000` | ajoute la revue IA des cas douteux | faible |
| `sendo evals [agent]` | rejoue les questions de référence d'un agent | requêtes vers l'agent |
| `sendo charge --url http://localhost:3000` | test de charge en local ou en préproduction | 0 |
| `sendo dette` | évolution des notes dans le temps | 0 |
| `sendo corrige M09` | prépare une refactorisation, pour validation | faible |
| `sendo rapport --format court` | rapport court, Markdown ou JSON | 0 |
| `sendo regles` | liste des vérifications et des seuils | 0 |
| `sendo demo` | crée un petit projet fragile et le vérifie | 0 |

Comme pour Ikerle : `--echec-sur critique` ou `--echec-sur elevee` pour bloquer, et `sendo: ignore[M02] raison` pour ignorer un cas justifié.

## Notes, seuils et blocages

Sendo donne trois notes sur 100, une par promesse (Solide, Modifiable, Scalable), avec le même barème qu'Ikerle.

| Gravité | Points retirés | Effet |
| --- | --- | --- |
| Critique | 25 | bloque la fusion et la mise en ligne |
| Élevée | 10 | bloque la mise en ligne |
| Moyenne | 4 | signalée |
| Faible | 1 | signalée |

Les seuils dépendent du type de projet, réglés dans `.sendo.json` :

- **site vitrine** : tests des formulaires et des pages clés, pas de test de charge poussé ;
- **appli ou SaaS** : seuils complets, test de charge avant chaque mise en ligne ;
- **agent IA** : questions de référence obligatoires, coût par requête suivi ;
- **prototype** : seulement les problèmes critiques bloquent.

Objectif avant une mise en ligne : 80 ou plus sur chaque note. Chaque baisse de seuil est notée avec sa raison.

## Corrections proposées

Une refactorisation n'est acceptée que si les mêmes tests passent avant et après : le comportement ne doit pas changer.

Circuit : problème détecté, explication en une phrase, correction proposée, ma validation, tests manquants écrits d'abord par Proba, application, tests relancés, nouvelle mesure.

| Problème | Correction proposée |
| --- | --- |
| Fonction ou fichier trop long | découper en fonctions ou modules nommés selon leur rôle |
| Code dupliqué | extraire une fonction commune |
| Valeurs en dur | les déplacer dans un fichier de configuration |
| Prompts dans le code | les sortir dans `prompts/*.md`, versionnés avec le code |
| Modèle IA appelé partout | un seul point d'appel (`ia/client`), le modèle choisi dans la configuration |
| Couches mélangées | accès aux données regroupé dans une couche dédiée |
| Appel IA ou API fragile | délai maximal, nouvelles tentatives espacées, message d'erreur clair |
| Requête en boucle | une seule requête groupée |
| Index manquant | migration qui crée l'index |
| Liste sans pagination | pagination et limite par défaut |
| État en mémoire | le déplacer en base ou dans un cache partagé |
| Tâche longue dans la requête | file d'attente, réponse immédiate puis traitement en arrière-plan |
| Historique sans limite | garder les derniers échanges et résumer les anciens |

## Règles de conduite

Sendo suit sept règles fixes.

1. Il ne modifie rien sans ma validation : il mesure, explique et propose.
2. Une refactorisation doit passer les mêmes tests avant et après ; sans tests, Proba les écrit d'abord.
3. Le test de charge ne vise que `localhost` ou la préproduction, jamais la production d'un client sans son accord écrit.
4. Il n'installe aucun outil sans mon accord.
5. Un problème déjà signalé par Ikerle n'est pas signalé une seconde fois.
6. Les secrets restent masqués dans les extraits envoyés à une IA, avec le même filtre qu'Ikerle.
7. Rapports, historique et cache restent sur mon PC, dans `.sendo/`, ignoré par git.

## Architecture technique

Sendo réutilise le moteur d'Ikerle au lieu de le recopier : même format de règle, même rapport, même triage IA, même cache.

- **Dépôt :** `untxia/sendo`, à côté du dossier `ikerle` sur mon PC.
- **Moteur commun :** Ikerle est installé comme dépendance locale (`pip install -e ../ikerle`) ; Sendo importe son moteur, son rapport et son triage IA.
- **Langage :** Python 3.11 ou plus récent, bibliothèque standard uniquement.
- **Rapport JSON identique à celui d'Ikerle :** Zaindari et Froga lisent les deux sans adaptation.

```text
sendo/
  cli.py            commandes
  adaptateurs/      un fichier par outil : eslint, tsc, vitest, playwright,
                    ruff, mypy, pytest, jscpd, knip, vulture, madge,
                    import_linter, supabase, k6
  regles/           règles maison : solide, modifiable, scalable
  evals.py          questions de référence des agents
  charge.py         pilotage de k6
  dette.py          historique et tendance des notes
  correctifs.py     refactorisations proposées
tests/              petits projets fragiles et sains générés à la volée
integrations/       skill Claude Code, GitHub Action
```

Dans chaque projet vérifié : `.sendo.json` (seuils et type de projet), `evals/` (questions de référence, suivies par git) et `.sendo/` (historique et cache, ignoré par git).

## Plan de construction

Sendo se construit en cinq phases, après la phase 1 d'Ikerle ; chacune doit passer sa porte avant la suivante.

| Phase | Ce qui est construit | Porte : critère pour passer à la suite |
| --- | --- | --- |
| 1 · Socle | outils ESLint, tsc, Vitest, ruff, mypy, pytest ; vérifications S01 à S05, rapport court, `sendo demo` | demo : tous les problèmes trouvés ; langile vérifié en moins d'une minute |
| 2 · Modifiable à souhait | complexité, doublons, code mort, dépendances ; règles maison M07 à M11 | aucune fausse alerte élevée ; un exemple sain par règle |
| 3 · Scalable | requêtes en boucle, index, pagination ; état en mémoire, historique, coût par requête | index manquant trouvé sur un test ; coût par requête affiché |
| 4 · Agents et charge | questions de référence des agents ; test de charge k6, revue IA économe | évals de Langile jugées sans IA ; charge testée en préproduction |
| 5 · Liens et tendance | évolution des notes dans le temps ; Proba, Begirale, Hargin, Froga lisent le rapport | notes visibles dans Zaindari ; Begirale lit le rapport d'abord |

Dès la fin de la phase 1, Sendo dit déjà si les tests de chaque projet existent et passent.

## Repos Claude Code utiles

Deux nouveaux repos de ma liste servent Sendo (Taste Skill et Graphify) ; les autres sont déjà prévus pour Ikerle ou installés.

| Repo | Rôle pour Sendo | Statut |
| --- | --- | --- |
| [Taste Skill](https://github.com/Leonxlnx/taste-skill) | aide Claude Code à écrire un code plus propre quand il applique une correction | à installer |
| [Serena](https://github.com/oraios/serena) | refactoriser par symbole (fonction, classe) sans relire des fichiers entiers | déjà prévu pour Ikerle |
| [Playwright MCP](https://github.com/microsoft/playwright-mcp) | tester les parcours complets dans le navigateur | déjà prévu pour Ikerle |
| Graphify | dessiner l'architecture du code pour repérer les modules trop liés | lien officiel à confirmer |
| [Context7](https://github.com/upstash/context7) | documentation à jour des outils (Vitest, ruff, k6…) | installé |

## Mise en place dans Claude Code

Sendo se construit dans Claude Code, après la phase 1 d'Ikerle, parce qu'il réutilise son moteur.

1. Terminer et valider la phase 1 d'Ikerle.
2. Créer le dépôt privé `untxia/sendo` et le cloner à côté du dossier `ikerle`.
3. Exporter ce document en Markdown et l'enregistrer sous `docs/CAHIER-DES-CHARGES.md` dans `sendo`.
4. Ouvrir le dossier `sendo` dans VS Code et coller le prompt ci-dessous dans Claude Code.

```text
Tu vas construire Sendo, l'outil qui vérifie que le code de mes projets est solide, modifiable à souhait et scalable.

Le cahier des charges complet est dans docs/CAHIER-DES-CHARGES.md : lis-le en entier avant de commencer.
Ikerle, mon chercheur en cybersécurité IA, est dans ../ikerle : réutilise son moteur, son rapport et son triage IA en l'installant comme dépendance locale. Ne recopie pas son code.

Contraintes :
- Python 3.11+, bibliothèque standard uniquement, compatible Windows, WSL et Linux.
- Le moins de tokens possible : outils gratuits d'abord, IA seulement en option (Ollama puis Haiku), avec cache et budget.
- N'installe aucun outil dans un projet vérifié sans ma validation ; indique la commande à lancer.
- Messages, rapports et commentaires en français.
- Ne modifie jamais un projet vérifié sans ma validation.

Commence par la phase 1 seulement :
1. Crée la structure du projet et un CLAUDE.md qui résume ses règles.
2. Implémente les adaptateurs ESLint, tsc, Vitest, ruff, mypy et pytest, les vérifications S01 à S05 et le rapport court.
3. Ajoute la commande sendo demo et des tests sur un petit projet fragile et un projet sain.
4. Montre-moi le résultat de sendo demo et de sendo verifie sur mon dépôt langile.
5. Attends ma validation avant la phase 2.
```

Phase 5 : demander à Claude Code de mettre à jour Proba, Begirale, Hargin et Froga dans Buruzagi pour qu'ils lisent le rapport de Sendo avant de relire le code.
