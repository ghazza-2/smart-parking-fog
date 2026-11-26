from common.attente import Attente
from zone_app.candidates import lister_candidats
from zone_app.locks import Verrous
from zone_app.sensors import Etats

PLACES = {
    "A01": {"zone": "A", "d_entree": 10, "d_sortie": 90, "type": "standard", "manoeuvre_base": 0.0, "voisins": ["A02"]},
    "A02": {"zone": "A", "d_entree": 20, "d_sortie": 80, "type": "standard", "manoeuvre_base": 0.2, "voisins": ["A01", "A03"]},
    "A03": {"zone": "A", "d_entree": 30, "d_sortie": 70, "type": "pmr", "manoeuvre_base": 0.2, "voisins": ["A02"]},
}
B = {"d_entree": (0, 100), "d_sortie": (0, 100)}
W = {"d_entree": .25, "d_sortie": .10, "occ_zone": .20, "manoeuvre": .20, "occ_prevue": .25}


def zone(t0=0):
    e = Etats(PLACES, anti_rebond_s=3, capteur_timeout_s=30)
    for pid in PLACES:
        e.maj(pid, "libre", t0)
    return e


def test_anti_rebond():
    e = zone()
    assert lister_candidats("A", PLACES, e, Verrous(), "standard", W, B, now=1) == []
    assert [c["id"] for c in lister_candidats("A", PLACES, e, Verrous(), "standard", W, B, now=5)] == ["A01", "A02"]


def test_filtre_type_et_occupation():
    e = zone()
    e.maj("A01", "occupe", 4)
    c = lister_candidats("A", PLACES, e, Verrous(), "standard", W, B, now=5)
    assert [x["id"] for x in c] == ["A02"] or c == []  # A01 occupée n'est jamais candidate
    assert all(x["id"] != "A01" for x in c)
    assert [x["id"] for x in lister_candidats("A", PLACES, e, Verrous(), "pmr", W, B, now=5)] == ["A03"]


def test_capteur_muet_exclu_et_compte_occupe():
    e = zone()
    assert e.effectif("A01", 100) == "inconnu"
    assert e.taux_occupation(100) == 1.0


def test_verrou_expire():
    v = Verrous()
    assert v.prendre("A01", 90, now=0)
    assert not v.prendre("A01", 90, now=10)
    assert v.est_verrouillee("A01", 10)
    assert v.prendre("A01", 90, now=100)


def test_place_verrouillee_non_candidate():
    e, v = zone(), Verrous()
    v.prendre("A01", 90, now=4)
    assert all(c["id"] != "A01" for c in lister_candidats("A", PLACES, e, v, "standard", W, B, now=5))


def test_attente_timeout_et_reponses():
    a = Attente()
    a.ouvrir("r", 2)
    a.recevoir("r", 1)
    assert a.attendre("r", 0.05) == [1]  # timeout : renvoie ce qui est arrivé
    a.ouvrir("s", 1)
    a.recevoir("s", "x")
    assert a.attendre("s", 1) == ["x"]


def test_verrou_libere_quand_la_voiture_est_garee():
    from zone_app.locks import Verrous
    v = Verrous()
    assert v.prendre("A01", 90, now=0) and v.est_verrouillee("A01", 5)
    v.liberer("A01")                                  # le capteur a signalé « occupe »
    assert not v.est_verrouillee("A01", 5) and v.prendre("A01", 90, now=6)
