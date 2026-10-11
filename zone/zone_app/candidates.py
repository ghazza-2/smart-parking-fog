"""Filtrage des places candidates + score partiel, renvoyés en liste triée."""
from common.scoring import score_partiel


def lister_candidats(zone, places, etats, verrous, type_place, poids, bornes, now):
    occ_zone = etats.taux_occupation(now)
    eff = etats.tous(now)
    res = []
    for pid, p in places.items():
        if eff[pid] != "libre" or not etats.stable(pid, now):
            continue
        if verrous.est_verrouillee(pid, now) or p["type"] != type_place:
            continue
        s = score_partiel(p, eff, occ_zone, bornes, poids)
        res.append({"id": pid, "zone": zone, "score": round(s, 4), "occ_zone": round(occ_zone, 3)})
    res.sort(key=lambda c: (c["score"], c["id"]))  # égalité : identifiant de place
    return res
