from entree_app.etat import EtatParking


def test_etat_reel_muet_et_reserve():
    e = EtatParking(capteur_timeout_s=30)
    e.telemetrie("A01", {"etat": "libre"}, 0)
    e.telemetrie("A02", {"etat": "occupe"}, 0)
    v = e.vue(["A01", "A02", "A03"], now=5)
    assert v["A01"]["etat"] == "libre" and not v["A01"]["reservee"]
    assert v["A02"]["etat"] == "occupe"
    assert v["A03"]["etat"] == "inconnu"            # jamais vu
    assert e.vue(["A01"], now=100)["A01"]["etat"] == "inconnu"  # capteur muet


def test_reservation_expire_et_ne_concerne_que_les_libres():
    e = EtatParking(30)
    e.telemetrie("A01", {"etat": "libre"}, 0)
    e.verrou_accorde("A01", 90, 0)
    assert e.vue(["A01"], 10)["A01"]["reservee"]
    e.telemetrie("A01", {"etat": "occupe"}, 11)               # la voiture s'est garée
    assert not e.vue(["A01"], 12)["A01"]["reservee"]
    e.telemetrie("A01", {"etat": "libre"}, 95)
    assert not e.vue(["A01"], 96)["A01"]["reservee"]  # verrou expiré


def test_journal_explique_chaque_changement_et_ignore_les_keepalive():
    e = EtatParking(30)
    e.telemetrie("A03", {"etat": "occupe", "ts": 10, "cause": "arrivee_guidee", "type": "pmr"}, 10)
    e.telemetrie("A03", {"etat": "occupe", "ts": 20}, 20)                         # keepalive : pas d'événement
    e.telemetrie("A03", {"etat": "libre", "ts": 5, "cause": "depart_manuel", "type": "pmr"}, 100)  # vieux retenu
    e.telemetrie("A03", {"etat": "libre", "ts": 100, "cause": "depart_manuel", "type": "pmr"}, 100)
    assert [j["cause"] for j in e.journal] == ["depart_manuel", "arrivee_guidee"]
    assert "tableau de bord" in e.journal[0]["texte"] and "guidé" in e.journal[1]["texte"]
    assert e.vue(["A03"], 101)["A03"]["derniere"] == e.journal[0]["texte"]


def test_echanges_entre_noeuds():
    e = EtatParking(30)
    e.heartbeat("A", 10)
    e.gossip("A", 3, 8, 8)
    x = e.echanges(["A", "B"], 12)
    assert x["zones"]["A"] == {"heartbeat_age": 2.0, "gossip": {"libres": 3, "total": 8, "age": 4.0}}
    assert x["zones"]["B"] == {"heartbeat_age": None, "gossip": None}
    assert x["compteurs"]["heartbeat"] == 1 and x["compteurs"]["gossip"] == 1
