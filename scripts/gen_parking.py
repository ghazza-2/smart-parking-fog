"""Génère config/parking.json (3 zones x 8 places, voisinage A-B-C).
À adapter plus tard à partir du CSV réel (distances, types, zones)."""
import json
import pathlib

ZONES = {
    "A": {"voisins": ["B"], "d0": 20},
    "B": {"voisins": ["A", "C"], "d0": 100},
    "C": {"voisins": ["B"], "d0": 180},
}
PAR_ZONE = 8

places = {}
for z, cfg in ZONES.items():
    ids = [f"{z}{i:02d}" for i in range(1, PAR_ZONE + 1)]
    for i, pid in enumerate(ids):
        d_entree = cfg["d0"] + i * 10
        places[pid] = {
            "zone": z,
            "d_entree": d_entree,
            "d_sortie": 270 - d_entree,
            "type": "pmr" if i == 0 else ("electrique" if i == PAR_ZONE - 1 else "standard"),
            "manoeuvre_base": 0.0 if i == 0 else 0.2,
            "voisins": [ids[j] for j in (i - 1, i + 1) if 0 <= j < PAR_ZONE],
        }

sortie = pathlib.Path(__file__).resolve().parent.parent / "config" / "parking.json"
sortie.write_text(
    json.dumps({"zones": {z: {"voisins": c["voisins"]} for z, c in ZONES.items()}, "places": places},
               indent=2, ensure_ascii=False),
    encoding="utf-8")
print(f"{len(places)} places écrites dans {sortie}")
