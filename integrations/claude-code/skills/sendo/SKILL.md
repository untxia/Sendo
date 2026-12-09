---
name: sendo
description: Vérifie qu'un projet est solide (tests, couverture, typage, linter, CI, erreurs avalées) modifiable à souhait (complexité, doublons, code mort, imports circulaires, prompts et appels IA dispersés) et scalable (index manquants, requêtes en boucle, coût par requête IA), sans dépenser de tokens, avec l'outil Sendo. À utiliser quand on demande « vérifie que le code est solide », « est-ce que les tests passent », « quelle est la couverture », « le code est-il facile à modifier », « est-ce que ça tiendra la charge », « combien coûte une requête », « les réponses de l'agent sont-elles toujours bonnes », « le projet se dégrade-t-il », ou avant une fusion ou une mise en ligne.
---

# Sendo

0. Nouveau projet ou projet repris sans `.sendo.json` : `sendo init <dossier>` montre le type deviné et les fichiers proposés ; ne lancer `--appliquer` qu'après validation de l'utilisateur.
1. Lancer `sendo verifie <dossier du projet>` (ou `python -m sendo verifie` depuis le dossier `sendo`). Au commit, ajouter `--changed`.
2. Lire le rapport court : une ligne par vérification (elle regroupe tous ses cas), `GRAVITÉ ID fichier:ligne message → correctif`. Les lignes `!` disent ce qui n'a pas pu être mesuré et la commande d'installation. « [à vérifier] » marque une mesure approchée : la confirmer en lisant le code cité avant de la présenter comme sûre.
3. Résumer en français : les trois notes, les lignes « Coût par requête », puis les problèmes du plus grave au moins grave. Un index proposé par C02 est prouvé par le plan SQLite : donner le `CREATE INDEX` du rapport, à mettre dans une migration.
4. Ne rien corriger ni installer sans validation. Proposer la correction ; pour des tests manquants, proposer de les faire écrire d'abord.
5. Après un changement de prompt, de modèle ou d'outil d'un agent : `sendo evals <agent>` (questions de référence jugées sans IA). Avant une mise en ligne : `sendo charge --url http://localhost:<port>`, jamais sur la production d'un client sans son accord écrit.
6. Ne lancer `--ia` (revue IA des cas « à vérifier ») que si l'utilisateur le demande ; Ollama d'abord.
7. Ne pas relire tout le code quand le rapport suffit : c'est là que se fait l'économie de tokens. `sendo rapport --dernier` relit le dernier rapport sans rien relancer.
8. « Le projet s'améliore-t-il ? », bilan du mois : `sendo dette <projet>` ou `sendo dette <dossier des projets>`. Citer les lignes `!` (baisses) en premier.
