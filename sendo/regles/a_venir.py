"""Vérifications des phases suivantes : décrites dès maintenant, actives plus tard.

Phases d'après le plan de construction : 2 Modifiable à souhait, 3 Scalable, 4 agents et charge.
S06 à S11 ne sont pas placées par le cahier des charges : elles sont rangées en phase 2, avec les règles maison.
"""

from __future__ import annotations

from ikerle.modeles import Gravite, Regle

E, M, F = Gravite.ELEVEE, Gravite.MOYENNE, Gravite.FAIBLE


def _a_venir(id_: str, titre: str, gravite: Gravite, methode: str, phase: int, correctif: str) -> Regle:
    return Regle(id=id_, titre=titre, gravite=gravite, owasp=(), methode=methode, motif=titre, conditions="à préciser",
                 correctif=correctif, portee="projet", phase=phase)


REGLES = [
    # S. Solide
    _a_venir("S06", "Appel IA ou API sans gestion d'erreur, délai maximal ni nouvelle tentative", E, "R+IA", 2,
             "délai maximal, nouvelles tentatives espacées, message d'erreur clair"),
    _a_venir("S07", "Erreurs avalées en silence (catch {} vide, except: pass)", M, "R", 2, "journaliser ou remonter l'erreur"),
    _a_venir("S08", "Migration de base sans retour arrière possible", M, "R", 2, "écrire la migration inverse"),
    _a_venir("S09", "Fichier de verrouillage des dépendances absent ou désynchronisé", M, "R", 2, "régénérer et versionner le fichier de verrouillage"),
    _a_venir("S10", "Aucune intégration continue qui lance les tests à chaque push", E, "R", 2, "ajouter un workflow qui lance les tests"),
    _a_venir("S11", "Réponse du modèle utilisée sans validation de format (Zod, Pydantic)", E, "R+IA", 2, "valider la réponse avec un schéma"),
    _a_venir("S12", "Questions de référence de l'agent en échec après un changement de prompt ou de modèle", E, "E", 4,
             "corriger le prompt ou revenir au modèle précédent"),
    # M. Modifiable à souhait
    _a_venir("M01", "Fonction de plus de 50 lignes", F, "O", 2, "découper en fonctions nommées selon leur rôle"),
    _a_venir("M02", "Fichier de plus de 400 lignes", M, "R", 2, "découper en modules nommés selon leur rôle"),
    _a_venir("M03", "Complexité trop forte : au-dessus de 10 (moyenne), de 20 (élevée)", M, "O", 2, "simplifier ou découper la fonction"),
    _a_venir("M04", "Code dupliqué au-delà de 5 % du projet", M, "O", 2, "extraire une fonction commune"),
    _a_venir("M05", "Code mort : fichiers, exports ou dépendances inutilisés", F, "O", 2, "supprimer après vérification"),
    _a_venir("M06", "Dépendances circulaires entre modules", E, "O", 2, "inverser ou extraire la dépendance commune"),
    _a_venir("M07", "Valeurs en dur (URL, prix, seuils, noms de modèles) au lieu d'une configuration", M, "R", 2,
             "les déplacer dans un fichier de configuration"),
    _a_venir("M08", "Prompts écrits au milieu du code au lieu de fichiers versionnés", M, "R", 2, "les sortir dans prompts/*.md"),
    _a_venir("M09", "Fournisseur IA appelé à plusieurs endroits : changer de modèle oblige à tout modifier", M, "R", 2,
             "un seul point d'appel (ia/client), le modèle choisi dans la configuration"),
    _a_venir("M10", "Couches mélangées : accès à la base de données depuis les composants d'interface", M, "R+IA", 2,
             "accès aux données regroupé dans une couche dédiée"),
    _a_venir("M11", "README ou CLAUDE.md absent, ou qui cite des commandes qui n'existent plus", F, "R", 2, "mettre la documentation à jour"),
    _a_venir("M12", "Conventions de nommage mélangées dans un même projet", F, "O", 2, "choisir une convention et s'y tenir"),
    # C. Scalable
    _a_venir("C01", "Requête en base lancée dans une boucle (N+1)", E, "R+IA", 3, "une seule requête groupée"),
    _a_venir("C02", "Colonne filtrée ou jointe sans index", M, "O", 3, "migration qui crée l'index"),
    _a_venir("C03", "Liste renvoyée sans pagination ni limite", M, "R", 3, "pagination et limite par défaut"),
    _a_venir("C04", "État gardé en mémoire du serveur qui casse avec plusieurs instances ou en serverless", E, "R+IA", 3,
             "le déplacer en base ou dans un cache partagé"),
    _a_venir("C05", "Tâche longue (IA, e-mail, import) exécutée pendant la requête au lieu d'une file d'attente", M, "R+IA", 3,
             "file d'attente, réponse immédiate puis traitement en arrière-plan"),
    _a_venir("C06", "Historique de conversation envoyé en entier au modèle, sans limite", M, "R", 3,
             "garder les derniers échanges et résumer les anciens"),
    _a_venir("C07", "Appels IA en série qui pourraient être faits en parallèle ou mis en cache", F, "R+IA", 3, "paralléliser ou mettre en cache"),
    _a_venir("C08", "Fichiers lourds servis sans compression ni CDN (en lien avec Berde)", F, "R", 3, "compresser et servir par un CDN"),
    _a_venir("C09", "Temps de réponse sous charge au-dessus du seuil fixé pour le projet", E, "C", 4, "trouver le goulot avec le test de charge"),
    _a_venir("C10", "Coût IA par requête qui grossit avec l'usage (tokens estimés par appel)", M, "R", 3, "limiter le contexte envoyé"),
]
