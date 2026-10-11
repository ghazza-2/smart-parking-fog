from datetime import datetime

from entree_app.predictor import Predicteur


class FauxClassifieur:
    classes_ = [0, 1]

    def predict_proba(self, X):  # occupation forte l'après-midi
        return [[0.2, 0.8] if 12 <= x[0] <= 18 else [0.8, 0.2] for x in X]


def avec_modele():
    p = Predicteur(None)
    p.modele, p.zones = FauxClassifieur(), {"A": 0, "B": 1}
    return p


def test_repli_sans_modele():
    assert Predicteur(None).predire("A", 0.6) == 0.6


def test_modele_par_ligne_selon_l_heure():
    p = avec_modele()
    assert p.predire("A", 0.1, datetime(2026, 10, 12, 15)) == 0.8
    assert p.predire("A", 0.1, datetime(2026, 10, 12, 3)) == 0.2


def test_zone_inconnue_repli():
    assert avec_modele().predire("Z", 0.4, datetime(2026, 10, 12, 15)) == 0.4