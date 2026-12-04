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


def test_a_interroger_ignore_muet_et_plein_sans_issue():
    p = pairs()
    for z in "BCD":
        p.heartbeat(z, 0)
    p.gossip("C", 0, 10, 0)          # annoncée pleine, et rien derrière elle
    p.gossip("D", 5, 10, 0)
    assert p.a_interroger(["B", "C", "D", "E"], 1) == ["B", "D"]  # B : pas de gossip, on tente ; E muette
    assert p.a_interroger(["B", "C", "D"], 8) == []               # tous muets


def test_voisin_plein_est_quand_meme_interroge_s_il_peut_relayer():
    """A-B-C : B est pleine mais C, derrière elle, ne l'est peut-être pas."""
    p = pairs()
    p.heartbeat("B", 0)
    p.gossip("B", 0, 8, 0)
    topo = {"A": ["B"], "B": ["A", "C"], "C": ["B"]}
    assert p.a_interroger(["B"], 1, topo, visites={"A"}) == ["B"]          # peut relayer vers C
    assert p.a_interroger(["B"], 1, topo, visites={"A", "C"}) == []        # C déjà visitée : inutile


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


def test_vue_pour_le_tableau_de_bord():
    p = pairs()
    p.heartbeat("B", 10)
    p.gossip("B", 3, 8, 8)
    v = p.vue(["B", "C"], 12)
    assert v["B"] == {"statut": "vivante", "heartbeat_age": 2.0, "gossip": {"libres": 3, "total": 8, "age": 4.0}}
    assert v["C"] == {"statut": "inconnue", "heartbeat_age": None, "gossip": None}


def test_resume_local_exclut_places_verrouillees():
    places = {"A01": {}, "A02": {}, "A03": {}}
    e, v = Etats(places, 3, 30), Verrous()
    for pid in places:
        e.maj(pid, "libre", 0)
    e.maj("A03", "occupe", 0)
    v.prendre("A01", 90, 0)
    assert resume_local(e, v, 1) == {"libres": 1, "total": 3}


class FauxTransport:
    def __init__(self, reponses=None, delai=0.0):
        self.appels, self.reponses, self.delai = [], reponses or {}, delai

    def poster(self, zone, chemin, payload, timeout_s):
        self.appels.append((zone, chemin, payload))
        time.sleep(self.delai)
        return self.reponses.get(zone)


def test_voisins_aucune_cible_n_appelle_personne_et_n_attend_pas():
    t = FauxTransport()
    v = Voisins("A", ["B"], pairs(), t)
    t0 = time.monotonic()
    assert v.chercher("r1", "standard", [], 3.0, 4, now=0) == []  # B jamais vue
    assert time.monotonic() - t0 < 0.2 and t.appels == []


def test_voisins_n_interroge_que_les_vivants_et_marque_les_visites():
    t = FauxTransport({"B": {"zone": "B", "places": [{"id": "B01", "score": .3, "chemin": ["B"]}]}})
    p = pairs()
    p.heartbeat("B", 0)  # B vivante, C muette
    v = Voisins("A", ["B", "C"], p, t)
    res = v.chercher("r2", "standard", [], 3.0, 4, now=1)
    assert [c["id"] for c in res] == ["B01"]
    assert [(z, c) for z, c, _ in t.appels] == [("B", "/pair/recherche")]
    corps = t.appels[0][2]
    assert corps["visites"] == ["A", "B"] and corps["ttl"] == 3 and corps["budget_s"] < 3.0


def test_voisins_pas_de_propagation_sans_budget_ni_ttl():
    t = FauxTransport({"B": {"places": []}})
    p = pairs(); p.heartbeat("B", 0)
    v = Voisins("A", ["B"], p, t)
    assert v.chercher("r", "standard", [], 3.0, 0, now=1) == []      # ttl épuisé
    assert v.chercher("r", "standard", [], 0.5, 4, now=1) == []      # budget épuisé
    assert t.appels == []


def test_voisins_un_voisin_lent_n_empeche_pas_de_repondre_avec_les_autres():
    class Mixte(FauxTransport):
        def poster(self, zone, chemin, payload, timeout_s):
            if zone == "C":
                time.sleep(2)   # C ne répond pas à temps
                return None
            return {"places": [{"id": "B01", "score": .3, "chemin": ["B"]}]}

    p = pairs(); p.heartbeat("B", 0); p.heartbeat("C", 0)
    v = Voisins("A", ["B", "C"], p, Mixte(), marge_s=0.4)
    t0 = time.monotonic()
    res = v.chercher("r", "standard", [], 1.0, 4, now=1)   # budget 0,6 s pour les voisins
    assert [c["id"] for c in res] == ["B01"] and time.monotonic() - t0 < 1.5


def test_verrou_va_au_premier_noeud_du_chemin_avec_la_suite():
    t = FauxTransport({"B": {"ok": True}})
    v = Voisins("A", ["B"], pairs(), t)
    assert v.verrouiller(["B", "C"], "r", "C02", 90, "standard") is True
    zone, chemin, corps = t.appels[0]
    assert (zone, chemin, corps["chemin"], corps["place_id"]) == ("B", "/pair/verrou", ["C"], "C02")
    assert v.verrouiller(["Z"], "r", "Z01", 90, "standard") is False        # pas un voisin direct
    assert v.verrouiller([], "r", "X", 90, "standard") is False
