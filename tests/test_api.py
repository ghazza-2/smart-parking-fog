from fastapi.testclient import TestClient

import entree_app.main as entree_main
import zone_app.main as zone_main
from entree_app.passerelle import Passerelle
from test_entree import ST, FauxHttp, PARKING, URLS
from test_p2p import Reseau, Horloge
from zone_app.noeud import Noeud
from common.predictor import Predicteur


def client_noeud():
    r, h = Reseau(), Horloge()
    n = Noeud("B", PARKING, ST, Predicteur(None), r.transport("B"), None, h)
    for pid in n.places:
        n.maj_telemetrie(pid, {"etat": "libre"})
    h.t += 10
    return TestClient(zone_main.construire_app(n)), n


def test_api_pair_gossip_repond_avec_son_propre_resume():
    c, n = client_noeud()
    rep = c.post("/pair/gossip", json={"de": "A", "libres": 4, "total": 8}).json()
    assert rep["de"] == "B" and rep["total"] == len(n.places)
    assert n.pairs.statut("A", n.horloge()) == "vivante" and n.pairs.libres("A", n.horloge()) == 4


def test_api_pair_recherche_et_verrou_et_demande_client():
    c, n = client_noeud()
    rech = c.post("/pair/recherche", json={"req_id": "r", "de": "A", "type": "standard", "visites": ["A", "B"],
                                           "budget_s": 3, "ttl": 2}).json()
    assert rech["zone"] == "B" and rech["places"][0]["chemin"] == ["B"]
    pid = rech["places"][0]["id"]
    assert c.post("/pair/verrou", json={"req_id": "r", "de": "A", "place_id": pid, "ttl": 90}).json() == {"ok": True}
    assert c.post("/pair/verrou", json={"req_id": "r", "de": "A", "place_id": pid, "ttl": 90}).json() == {"ok": False}
    d = c.post("/api/demande", json={"type": "standard"}).json()
    assert d["statut"] == "ok" and d["zone"] == "B" and d["place"] != pid
    assert c.get("/api/etat").json()["zone"] == "B"
    assert c.post("/api/depart", json={"place": "A01"}).status_code == 404


def test_api_entree():
    h = FauxHttp()
    p = Passerelle(PARKING, URLS, ST, h, horloge=lambda: 100.0)
    p.rafraichir()
    c = TestClient(entree_main.construire_app(p))
    assert c.post("/api/demande", json={"zone": "A", "type": "standard"}).json()["place"] == "A01"
    assert c.post("/api/demande", json={"zone": "Z"}).status_code == 404
    assert c.get("/api/etat").json()["zones"] == {"A": True, "B": True, "C": True}
    assert set(c.get("/api/parking").json()) == {"zones", "places", "types"}
    assert c.get("/").status_code == 200
    assert c.post("/api/depart", json={"place": "B02"}).json()["statut"] == "ok"
