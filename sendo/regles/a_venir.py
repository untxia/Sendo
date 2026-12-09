"""Vérifications des phases suivantes : décrites dès maintenant, actives plus tard.

Phases d'après le plan de construction : 3 Scalable, 4 agents et charge.
"""

from __future__ import annotations

from ikerle.modeles import Gravite, Regle

E, M, F = Gravite.ELEVEE, Gravite.MOYENNE, Gravite.FAIBLE


def _a_venir(id_: str, titre: str, gravite: Gravite, methode: str, phase: int, correctif: str) -> Regle:
    return Regle(id=id_, titre=titre, gravite=gravite, owasp=(), methode=methode, motif=titre, conditions="à préciser",
                 correctif=correctif, portee="projet", phase=phase)


REGLES = [
    # S. Solide
    _a_venir("S12", "Questions de référence de l'agent en échec après un changement de prompt ou de modèle", E, "E", 4,
             "corriger le prompt ou revenir au modèle précédent"),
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
