import threading
import time

from zone_app.gossip import Pairs, resume_local
from zone_app.locks import Verrous
from zone_app.neighbors import Voisins
from zone_app.sensors import Etats


def pairs():
    return Pairs("A", heartbeat_timeout_s=6, gossip_peremption_s=10)


def test_zone_jamais_vue_ou_muette_est_inconnue():
    p = pairs()
    assert p.statut("B", 0) == "inconnue"
    p.heartbeat("B", 0)
    assert p.statut("B", 5) == "vivante"
    assert p.statut("B", 7) == "inconnue"
    p.heartbeat("B", 8)  # elle revient
    assert p.statut("B", 9) == "vivante"


def test_ses_propres_messages_sont_ignores():
    p = pairs()
    p.heartbeat("A", 0)
    p.gossip("A", 3, 10, 0)
    assert p.statut("A", 1) == "inconnue" and p.libres("A", 1) is None


def test_gossip_perime():
    p = pairs()
    p.gossip("B", 4, 10, 0)
    assert p.libres("B", 5) == 4
    assert p.libres("B", 11) is None


def test_a_interroger_ignore_muet_et_plein():
    p = pairs()
    for z in "BCD":
        p.heartbeat(z, 0)
    p.gossip("C", 0, 10, 0)          # annoncée pleine
    p.gossip("D", 5, 10, 0)
    assert p.a_interroger(["B", "C", "D", "E"], 1) == ["B", "D"]  # B : pas de gossip, on tente
    assert p.a_interroger(["B", "C", "D"], 8) == []               # tous muets


def test_gossip_plein_perime_ne_bloque_plus():
    p = pairs()
    p.heartbeat("C", 0); p.gossip("C", 0, 10, 0)
    p.heartbeat("C", 11)  # vivante, mais l'info « pleine » a plus de 10 s
    assert p.a_interroger(["C"], 12) == ["C"]


def test_transitions():
    p = pairs()
    p.heartbeat("B", 0)
    assert p.transitions(["B", "C"], 1) == [("B", None, "vivante"), ("C", None, "inconnue")]
    assert p.transitions(["B", "C"], 2) == []
    assert p.transitions(["B", "C"], 10) == [("B", "vivante", "inconnue")]


def test_resume_local_exclut_places_verrouillees():
    places = {"A01": {}, "A02": {}, "A03": {}}
    e, v = Etats(places, 3, 30), Verrous()
    for pid in places:
        e.maj(pid, "libre", 0)
    e.maj("A03", "occupe", 0)
    v.prendre("A01", 90, 0)
    assert resume_local(e, v, 1) == {"libres": 1, "total": 3}


class FauxBus:
    def __init__(self):
        self.publies = []

    def publish(self, topic, payload, retain=False):
        self.publies.append((topic, payload))


def test_voisins_aucune_cible_ne_publie_rien_et_n_attend_pas():
    bus, p = FauxBus(), pairs()
    v = Voisins(bus, "A", ["B"], timeout_s=1.5, pairs=p)
    t0 = time.monotonic()
    assert v.interroger("r1", "standard", now=0) == []  # B jamais vue
    assert time.monotonic() - t0 < 0.2 and bus.publies == []


def test_voisins_n_interroge_que_les_vivants_et_repond_sans_attendre_le_timeout():
    bus, p = FauxBus(), pairs()
    p.heartbeat("B", 0)  # B vivante, C muette
    v = Voisins(bus, "A", ["B", "C"], timeout_s=1.5, pairs=p)

    def repondre():
        time.sleep(0.05)
        v.recevoir("t", {"req_id": "r2", "zone": "B", "places": [{"id": "B01", "score": .3}]})

    threading.Thread(target=repondre).start()
    t0 = time.monotonic()
    res = v.interroger("r2", "standard", now=1)
    assert [c["id"] for c in res] == ["B01"]
    assert time.monotonic() - t0 < 1.0  # 1 seule réponse attendue : pas de timeout de 1,5 s
    assert [t for t, _ in bus.publies] == ["parking/B/voisin/demande"]
