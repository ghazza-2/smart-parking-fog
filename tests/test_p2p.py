"""Trois nœuds fog A - B - C reliés en mémoire : on vérifie le comportement pair-à-pair, sans réseau."""
import json
import pathlib

import pytest
import yaml

from common.predictor import Predicteur
from zone_app.noeud import Noeud

CONFIG = pathlib.Path(__file__).resolve().parent.parent / "config"
PARKING = json.loads((CONFIG / "parking.json").read_text(encoding="utf-8"))
ST = yaml.safe_load((CONFIG / "settings.yaml").read_text(encoding="utf-8"))
TOPO = {z: c["voisins"] for z, c in PARKING["zones"].items()}      # A - B - C


class Horloge:
    t = 100.0

    def __call__(self):
        return self.t


class Reseau:
    """Relie les nœuds entre eux ; refuse tout appel vers un nœud qui n'est pas voisin direct de l'appelant."""

    def __init__(self):
        self.noeuds, self.hors_ligne, self.appels = {}, set(), []

    def transport(self, source):
        reseau = self

        class T:
            def poster(self, zone, chemin, payload, timeout_s):
                assert zone in TOPO[source], f"{source} ne doit parler qu'à ses voisins directs, pas à {zone}"
                reseau.appels.append((source, zone, chemin))
                if zone in reseau.hors_ligne:
                    return None
                n = reseau.noeuds[zone]
                return {"/pair/gossip": n.recevoir_gossip, "/pair/recherche": n.traiter_recherche,
                        "/pair/verrou": n.traiter_verrou}[chemin](payload)

        return T()

    def entre(self, source=None, chemin=None):
        return [(s, z, c) for s, z, c in self.appels if (source in (None, s)) and (chemin in (None, c))]


@pytest.fixture
def parking():
    h, reseau, attributions = Horloge(), Reseau(), []
    for z in "ABC":
        reseau.noeuds[z] = Noeud(z, PARKING, ST, Predicteur(None), reseau.transport(z),
                                 lambda pid, typ: attributions.append((pid, typ)), h)
    for n in reseau.noeuds.values():       # tous les capteurs : libre sauf les places occupées au départ
        for pid in n.places:
            n.maj_telemetrie(pid, {"etat": "occupe" if pid in ST["simulation"]["occupees_au_depart"] else "libre"})
    h.t += 10                              # anti-rebond écoulé
    for n in reseau.noeuds.values():
        n.envoyer_gossip()
    reseau.appels.clear()
    reseau.h, reseau.attributions = h, attributions
    return reseau


def saturer(n):
    for pid in n.places:
        n.maj_telemetrie(pid, {"etat": "occupe"})
    n.etats.anti_rebond_s = 0


def test_zone_locale_suffit_aucun_message_aux_voisins(parking):
    r = parking.noeuds["A"].attribuer("standard")
    assert r["statut"] == "ok" and r["zone"] == "A" and r["chemin"] == ["A"] and not r["via_voisins"]
    assert parking.entre(chemin="/pair/recherche") == [] and parking.entre(chemin="/pair/verrou") == []
    assert parking.attributions[-1][0] == r["place"]
    assert parking.noeuds["A"].verrous.est_verrouillee(r["place"], parking.h())


def test_a_pleine_a_interroge_son_voisin_direct_b(parking):
    saturer(parking.noeuds["A"])
    r = parking.noeuds["A"].attribuer("standard")
    assert r["statut"] == "ok" and r["zone"] == "B" and r["chemin"] == ["B"] and r["via_voisins"]
    assert r["hors_zone_souhaitee"]
    assert parking.noeuds["B"].verrous.est_verrouillee(r["place"], parking.h())   # verrou posé chez le propriétaire
    assert parking.entre("A", "/pair/recherche")


def test_cascade_a_b_c_chaque_noeud_ne_parle_qu_a_ses_voisins(parking):
    saturer(parking.noeuds["A"]); saturer(parking.noeuds["B"])
    r = parking.noeuds["A"].attribuer("standard")
    assert r["statut"] == "ok" and r["zone"] == "C" and r["chemin"] == ["B", "C"]
    assert parking.noeuds["C"].verrous.est_verrouillee(r["place"], parking.h())
    assert parking.attributions[-1][0] == r["place"]            # le simulateur de C est prévenu, pas celui de A
    # A n'a parlé qu'à B ; c'est B qui a relayé la recherche et le verrou vers C ; B n'a pas rappelé A
    assert {z for _, z, _ in parking.entre("A", "/pair/recherche")} == {"B"}
    assert [(s, z) for s, z, _ in parking.entre(chemin="/pair/recherche")] == [("A", "B"), ("B", "C")]
    assert [(s, z) for s, z, _ in parking.entre(chemin="/pair/verrou")] == [("A", "B"), ("B", "C")]


def test_noeud_du_milieu_interroge_ses_deux_voisins(parking):
    saturer(parking.noeuds["B"])
    r = parking.noeuds["B"].attribuer("standard")
    assert r["statut"] == "ok" and r["zone"] in "AC"
    assert {z for _, z, _ in parking.entre("B", "/pair/recherche")} == {"A", "C"}


def test_voisin_muet_n_est_plus_interroge_et_la_cascade_s_arrete(parking):
    saturer(parking.noeuds["A"])
    parking.hors_ligne.add("B")
    parking.h.t += 10                       # le heartbeat de B est périmé chez A
    parking.noeuds["A"].envoyer_gossip()
    parking.appels.clear()
    r = parking.noeuds["A"].attribuer("standard")
    assert r["statut"] == "complet"          # C n'est joignable que par B
    assert parking.entre("A", "/pair/recherche") == []


def test_parking_complet(parking):
    for n in parking.noeuds.values():
        saturer(n)
    r = parking.noeuds["A"].attribuer("standard")
    assert r["statut"] == "complet"
    assert parking.noeuds["A"].etat()["message"] == "Parking complet"


def test_une_recherche_n_est_traitee_qu_une_fois_par_noeud(parking):
    b = parking.noeuds["B"]
    msg = {"req_id": "x1", "de": "A", "type": "standard", "visites": ["A", "B"], "budget_s": 3, "ttl": 3}
    assert b.traiter_recherche(msg)["places"] != []
    assert b.traiter_recherche(msg)["places"] == []


def test_deux_conducteurs_jamais_la_meme_place(parking):
    places = [parking.noeuds["A"].attribuer("standard")["place"] for _ in range(6)]
    assert len(set(places)) == 6


def test_verrou_refuse_si_la_place_est_deja_reservee_chez_le_proprietaire(parking):
    saturer(parking.noeuds["A"]); saturer(parking.noeuds["B"])
    c = parking.noeuds["C"]
    meilleure = c.candidats_locaux("standard", parking.h())[0]["id"]
    assert c._verrou_local(meilleure, 90, "standard")            # un autre conducteur l'a déjà prise
    r = parking.noeuds["A"].attribuer("standard")
    assert r["statut"] == "ok" and r["place"] != meilleure       # la recherche ne la propose plus


def test_verrou_relaye_echoue_si_la_place_n_est_plus_libre(parking):
    a = parking.noeuds["A"]
    assert a.voisins.verrouiller(["B", "C"], "r", "C03", 90, "standard") is False   # C03 occupée au départ
    assert a.voisins.verrouiller(["B", "C"], "r", "C01", 90, "pmr") is True


def test_etat_du_noeud_pour_l_entree(parking):
    e = parking.noeuds["B"].etat()
    assert e["zone"] == "B" and set(e["voisins"]) == {"A", "C"} and e["total"] == len(parking.noeuds["B"].places)
    assert e["voisins"]["A"]["statut"] == "vivante" and e["voisins"]["C"]["gossip"]["total"] > 0
    assert e["places"]["B02"]["etat"] == "occupe"


def test_trace_style_wireshark_de_la_cascade(parking):
    saturer(parking.noeuds["A"]); saturer(parking.noeuds["B"])
    parking.noeuds["A"].attribuer("standard")
    lignes = [m for z in "ABC" for m in parking.noeuds[z].trace.liste() if m["type"] == "recherche"]
    lignes.sort(key=lambda m: (m["ts"], m["id"]))
    assert [(m["src"], m["dst"], m["sens"]) for m in lignes if m["sens"] == "requete"] == [("A", "B", "requete"), ("B", "C", "requete")]
    rep_c = next(m for m in lignes if m["src"] == "C" and m["dst"] == "B")
    assert rep_c["sens"] == "reponse" and "place(s)" in rep_c["detail"] and rep_c["ms"] is not None
    verrous = [m for z in "AB" for m in parking.noeuds[z].trace.liste() if m["type"] == "verrou" and m["sens"] == "reponse"]
    assert len(verrous) == 2 and all(m["ok"] for m in verrous)


def test_trace_marque_un_voisin_injoignable(parking):
    saturer(parking.noeuds["A"])
    parking.hors_ligne.add("B")
    parking.noeuds["A"].envoyer_gossip()
    m = [x for x in parking.noeuds["A"].trace.liste() if x["type"] == "gossip" and x["sens"] == "reponse"][-1]
    assert m["src"] == "B" and m["dst"] == "A" and m["ok"] is False and "aucune réponse" in m["detail"]
