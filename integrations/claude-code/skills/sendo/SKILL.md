---
name: sendo
description: Vérifie qu'un projet est solide (tests, couverture, typage, linter, CI, erreurs avalées) et modifiable à souhait (complexité, doublons, code mort, imports circulaires, prompts et appels IA dispersés), sans dépenser de tokens, avec l'outil Sendo. À utiliser quand on demande « vérifie que le code est solide », « est-ce que les tests passent », « quelle est la couverture », « le code est-il facile à modifier », ou avant une fusion ou une mise en ligne.
---

# Sendo

1. Lancer `sendo verifie <dossier du projet>` (ou `python -m sendo verifie` depuis le dossier `sendo`). Au commit, ajouter `--changed`.
2. Lire le rapport court : une ligne par vérification (elle regroupe tous ses cas), `GRAVITÉ ID fichier:ligne message → correctif`. Les lignes `!` disent ce qui n'a pas pu être mesuré et la commande d'installation. « [à vérifier] » marque une mesure approchée : la confirmer en lisant le code cité avant de la présenter comme sûre.
3. Résumer en français : les trois notes, puis les problèmes du plus grave au moins grave.
4. Ne rien corriger ni installer sans validation. Proposer la correction ; pour des tests manquants, proposer de les faire écrire d'abord.
5. Ne pas relire tout le code quand le rapport suffit : c'est là que se fait l'économie de tokens.
