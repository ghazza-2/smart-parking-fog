"""Décision finale : score de la zone + occupation prévue + petite pénalité hors zone souhaitée."""


def classer(candidats, zone_souhaitee, predicteur, w_prevue, penalite_voisin):
    uniques = {}
    for c in candidats:
        uniques.setdefault(c["id"], c)
    res = []
    for c in uniques.values():
        prevue = predicteur.predire(c["zone"], c["occ_zone"])
        final = c["score"] + w_prevue * prevue
        if c["zone"] != zone_souhaitee:
            final += penalite_voisin
        res.append({**c, "occ_prevue": round(prevue, 3), "score_final": round(final, 4)})
    res.sort(key=lambda c: (c["score_final"], c["id"]))
    return res
