from zone_app.journal import Journal


def test_journal_explique_chaque_changement_et_ignore_les_keepalive():
    j = Journal()
    j.enregistrer("A03", {"etat": "occupe", "ts": 10, "cause": "arrivee_guidee", "type": "pmr"}, 10)
    j.enregistrer("A03", {"etat": "occupe", "ts": 20}, 20)                                    # keepalive : rien
    j.enregistrer("A03", {"etat": "libre", "ts": 5, "cause": "depart_manuel", "type": "pmr"}, 100)  # vieux retenu
    j.enregistrer("A03", {"etat": "libre", "ts": 100, "cause": "depart_manuel", "type": "pmr"}, 100)
    ev = j.evenements()
    assert [e["cause"] for e in ev] == ["depart_manuel", "arrivee_guidee"]
    assert "tableau de bord" in ev[0]["texte"] and "guidé" in ev[1]["texte"]
    assert j.derniere("A03") == ev[0]["texte"] and j.derniere("A09") is None
