import pytest
from sim_core import Simulation

TYPES = ["pmr", "electrique"] + ["standard"] * 8
PLACES = {f"{z}{i + 1:02d}": {"zone": z, "type": TYPES[i], "d_entree": 20 + 10 * i} for z in "AB" for i in range(10)}
IDS = sorted(PLACES)
DEPART = ["A03", "B05"]


def sim(**kw):
    return Simulation(PLACES, IDS, DEPART, delai_guide_s=8, **kw)


def occupees(s):
    return sorted(p for p in IDS if s.etat_de(p) == "occupe")


def test_etat_de_depart_fixe_et_deterministe():
    assert occupees(sim()) == DEPART and occupees(sim()) == DEPART


def test_aucun_changement_sans_demande():
    s = sim()
    for t in range(0, 5000):  # plus d'une heure sans aucune demande
        assert s.tick(t) == []
    assert occupees(s) == DEPART


def test_conducteur_guide_se_gare_apres_le_delai_et_pas_avant():
    s = sim()
    s.attendre("A02", "standard", now=100)
    assert s.tick(107.9) == [] and s.etat_de("A02") == "libre"   # il est encore en route
    ev = s.tick(108)
    assert ev == [{"pid": "A02", "etat": "occupe", "cause": "arrivee_guidee", "type": "standard"}]
    assert s.tick(200) == []                                      # un seul changement, pas de bascule ensuite


def test_depart_manuel_libere_la_place_et_seulement_elle():
    s = sim()
    ev = s.appliquer({"cmd": "depart", "cible": "A03"}, 0)
    assert [(e["pid"], e["etat"], e["cause"]) for e in ev] == [("A03", "libre", "depart_manuel")]
    assert occupees(s) == ["B05"]
    assert s.appliquer({"cmd": "depart", "cible": "A03"}, 1) == []  # déjà libre : rien ne change


def test_depart_vise_une_place_pas_une_zone():
    with pytest.raises(ValueError):
        sim().appliquer({"cmd": "depart", "cible": "A"}, 0)


def test_saturer_puis_liberer_retrouve_l_etat_de_depart():
    s = sim()
    pub = s.appliquer({"cmd": "saturer", "zone": "A"}, 0)
    assert len(pub) == 10 and all(s.etat_de(p) == "occupe" for p in IDS if p.startswith("A"))
    s.attendre("B01", "pmr", 0)                      # les autres zones restent normales
    s.appliquer({"cmd": "liberer", "zone": "A"}, 1)
    assert occupees(s) == DEPART


def test_zone_saturee_n_accueille_plus_de_conducteur():
    s = sim()
    s.appliquer({"cmd": "saturer", "zone": "A"}, 0)
    s.attendre("A02", "standard", 0)
    assert s.tick(50) == []


def test_muet_ne_publie_plus_puis_reparle():
    s = sim()
    s.appliquer({"cmd": "muet", "cible": "A03"}, 0)
    assert "A03" not in s.a_republier()
    assert s.appliquer({"cmd": "depart", "cible": "A03"}, 0) == []   # capteur muet : aucun changement visible
    assert s.appliquer({"cmd": "parler", "cible": "A03"}, 1) == [{"pid": "A03", "etat": "occupe"}]


def test_muet_sur_une_zone_entiere():
    s = sim()
    s.appliquer({"cmd": "muet", "cible": "B"}, 0)
    assert not any(p.startswith("B") for p in s.a_republier())


def test_auto_remet_tout_a_zero():
    s = sim()
    s.appliquer({"cmd": "saturer", "zone": "A"}, 0)
    s.appliquer({"cmd": "muet", "cible": "B02"}, 0)
    s.attendre("B04", "standard", 0)
    s.appliquer({"cmd": "auto"}, 1)
    assert not s.saturees and not s.muets and not s.attendus and occupees(s) == DEPART


def test_commandes_invalides():
    s = sim()
    for cmd in ({"cmd": "boum"}, {"cmd": "saturer", "zone": "Z"}, {"cmd": "muet", "cible": "X99"}):
        with pytest.raises(ValueError):
            s.appliquer(cmd, 0)
