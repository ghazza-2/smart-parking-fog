from common.scoring import PENALITE, manoeuvre, normaliser, score_partiel

P = {"d_entree": 50, "d_sortie": 50, "manoeuvre_base": 0.2, "voisins": ["X1", "X2"]}
BORNES = {"d_entree": (0, 100), "d_sortie": (0, 100)}
W = {"d_entree": .25, "d_sortie": .10, "occ_zone": .20, "manoeuvre": .20, "occ_prevue": .25}


def test_penalite_voisins():
    assert manoeuvre(P, {"X1": "libre", "X2": "libre"}) == 0.2
    assert abs(manoeuvre(P, {"X1": "occupe", "X2": "libre"}) - (0.2 + PENALITE[1])) < 1e-9
    assert abs(manoeuvre(P, {"X1": "occupe", "X2": "occupe"}) - (0.2 + PENALITE[2])) < 1e-9


def test_voisin_muet_compte_occupe():
    assert manoeuvre(P, {"X1": "inconnu", "X2": "libre"}) == manoeuvre(P, {"X1": "occupe", "X2": "libre"})


def test_normaliser():
    assert normaliser(50, (0, 100)) == 0.5
    assert normaliser(5, (5, 5)) == 0.0


def test_place_proche_et_facile_meilleure():
    proche = {**P, "d_entree": 10, "manoeuvre_base": 0.0}
    loin = {**P, "d_entree": 90}
    e = {"X1": "libre", "X2": "libre"}
    assert score_partiel(proche, e, 0.3, BORNES, W) < score_partiel(loin, e, 0.3, BORNES, W)
