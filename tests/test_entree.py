from entree_app.passerelle import Passerelle
import json
import pathlib

import yaml

CONFIG = pathlib.Path(__file__).resolve().parent.parent / "config"
PARKING = json.loads((CONFIG / "parking.json").read_text(encoding="utf-8"))
ST = yaml.safe_load((CONFIG / "settings.yaml").read_text(encoding="utf-8"))
URLS = {z: f"http://{z}" for z in "ABC"}


def etat_noeud(z, now=100.0, hors_ligne=False):
    places = {pid: {"etat": "libre", "reservee": False, "derniere": None}
              for pid, p in PARKING["places"].items() if p["zone"] == z}
    return {"zone": z, "ts": now, "depuis_s": 60, "places": places, "libres": len(places), "total": len(places),
            "voisins": {v: {"statut": "vivante", "heartbeat_age": 1.0, "gossip": None}
                        for v in PARKING["zones"][z]["voisins"]},
            "historique": [{"ts": now - len(z), "noeud": z, "zone_souhaitee": z, "type": "standard", "statut": "ok",
                            "zone": z, "place": f"{z}01", "score_final": 0.3}],
            "evenements": [], "compteurs": {"gossip_recu": 5, "telemetrie": 10}, "message": ""}


class FauxHttp:
    def __init__(self, hors_ligne=()):
        self.hors_ligne, self.posts = set(hors_ligne), []

    def lire(self, url, timeout_s):
        z = url.split("//")[1].split("/")[0]
        return None if z in self.hors_ligne else etat_noeud(z)

    def poster(self, url, donnees, timeout_s):
        z = url.split("//")[1].split("/")[0]
        self.posts.append((z, url.rsplit("/", 2)[-2] + "/" + url.rsplit("/", 1)[-1], donnees))
        if z in self.hors_ligne:
            return None
        return {"statut": "ok", "zone": z, "place": f"{z}01", "affichage": f"Zone {z}, place {z}01"}


def passerelle(hors_ligne=()):
    h = FauxHttp(hors_ligne)
    p = Passerelle(PARKING, URLS, ST, h, horloge=lambda: 100.0)
    p.rafraichir()
    return p, h


def test_la_demande_est_transmise_au_noeud_de_la_zone_choisie_sans_decision_locale():
    p, h = passerelle()
    rep, err = p.demande("B", "pmr")
    assert rep["zone"] == "B" and err is None
    assert h.posts == [("B", "api/demande", {"type": "pmr", "zone_souhaitee": "B"})]
    assert p.dernier["message"] == "Zone B, place B01"


def test_noeud_hors_ligne_la_demande_va_a_un_voisin_direct_avec_la_zone_souhaitee():
    p, h = passerelle(hors_ligne={"B"})
    rep, _ = p.demande("B", "standard")
    assert rep["zone"] == "A" and h.posts[0] == ("A", "api/demande", {"type": "standard", "zone_souhaitee": "B"})


def test_aucun_noeud_disponible():
    p, _ = passerelle(hors_ligne={"A", "B", "C"})
    rep, err = p.demande("A", "standard")
    assert rep is None and err and p.dernier["message"] == "Service indisponible"
    assert p.vue()["historique"][0]["statut"] == "indisponible"


def test_vue_d_ensemble_agrege_les_noeuds_et_marque_les_absents_inconnus():
    p, _ = passerelle(hors_ligne={"C"})
    v = p.vue()
    assert v["zones"] == {"A": True, "B": True, "C": False}
    assert v["places"]["A01"]["etat"] == "libre" and v["places"]["C01"]["etat"] == "inconnu"
    assert {(l["de"], l["vers"]) for l in v["echanges"]["liens"]} == {("A", "B"), ("B", "A"), ("B", "C")}
    assert v["echanges"]["compteurs"]["gossip_recu"] == 10 and len(v["historique"]) == 2


def test_depart_est_transmis_au_noeud_proprietaire_de_la_place():
    p, h = passerelle()
    assert p.depart("C03") and h.posts[-1][0] == "C"


def test_trace_fusionnee_avec_correction_d_horloge_et_demande_de_l_entree():
    class HttpDecale(FauxHttp):
        def lire(self, url, timeout_s):
            e = super().lire(url, timeout_s)
            if "//B" in url:   # le PC de B a 50 s de retard sur l'entrée
                e["ts"] -= 50
                e["trace"] = [{"id": 1, "ts": 49.0, "src": "B", "dst": "C", "sens": "requete",
                               "type": "recherche", "req_id": "r", "detail": "x", "ok": True, "ms": None}]
            return e

    p = Passerelle(PARKING, URLS, ST, HttpDecale(), horloge=lambda: 100.0)
    p.rafraichir()
    p.demande("B", "standard")
    t = p.vue()["trace"]
    assert [(m["src"], m["dst"], m["type"]) for m in t] == [("B", "C", "recherche"), ("Entrée", "B", "demande"),
                                                            ("B", "Entrée", "demande")]
    assert t[0]["ts"] == 99.0      # 49 s sur l’horloge de B + 50 s de décalage = 99 sur l’horloge de l’entrée ; horodatage recalé sur l'horloge de l'entrée
