"""Fonction de score (0 = meilleur, 1 = pire). La zone calcule tout sauf l'occupation prévue,
ajoutée ensuite par le nœud qui décide grâce au modèle prédictif."""

PENALITE = {0: 0.0, 1: 0.25, 2: 0.6}


def normaliser(valeur, borne):
    mini, maxi = borne
    return 0.0 if maxi == mini else (valeur - mini) / (maxi - mini)


def manoeuvre(place, etats_voisins):
    """etats_voisins : {id: 'libre'|'occupe'|'inconnu'}. Un voisin muet compte comme occupé."""
    occ = sum(1 for v in place["voisins"] if etats_voisins.get(v, "inconnu") != "libre")
    return min(1.0, place["manoeuvre_base"] + PENALITE[min(occ, 2)])


def score_partiel(place, etats_voisins, occ_zone, bornes, w):
    return (w["d_entree"] * normaliser(place["d_entree"], bornes["d_entree"])
            + w["d_sortie"] * normaliser(place["d_sortie"], bornes["d_sortie"])
            + w["occ_zone"] * occ_zone
            + w["manoeuvre"] * manoeuvre(place, etats_voisins))
