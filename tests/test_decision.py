from entree_app.decision import classer


class Faux:
    def __init__(self, prevu): self.prevu = prevu
    def predire(self, zone, occ): return self.prevu.get(zone, occ)


def test_penalite_hors_zone_et_prediction():
    cands = [{"id": "B01", "zone": "B", "score": 0.30, "occ_zone": 0.5},
             {"id": "A01", "zone": "A", "score": 0.32, "occ_zone": 0.5}]
    # B est la zone souhaitée mais devrait se remplir : A (voisine) devient meilleure
    res = classer(cands, "B", Faux({"B": 0.95, "A": 0.1}), w_prevue=0.25, penalite_voisin=0.05)
    assert res[0]["id"] == "A01"


def test_egalite_departage_par_id_et_dedoublonnage():
    cands = [{"id": "B02", "zone": "B", "score": 0.3, "occ_zone": 0.5},
             {"id": "B01", "zone": "B", "score": 0.3, "occ_zone": 0.5},
             {"id": "B01", "zone": "B", "score": 0.3, "occ_zone": 0.5}]
    res = classer(cands, "B", Faux({}), 0.25, 0.05)
    assert [c["id"] for c in res] == ["B01", "B02"]
