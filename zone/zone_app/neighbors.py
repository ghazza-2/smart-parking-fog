"""Zone pleine : interroge ses voisins directs (un seul niveau, pas de cascade)."""
from common import topics
from common.attente import Attente


class Voisins:
    def __init__(self, bus, zone, voisins, timeout_s):
        self.bus, self.zone, self.voisins, self.timeout_s = bus, zone, voisins, timeout_s
        self._attente = Attente()

    def interroger(self, req_id, type_place):
        if not self.voisins:
            return []
        self._attente.ouvrir(req_id, len(self.voisins))
        for v in self.voisins:
            self.bus.publish(topics.voisin_demande(v),
                             {"req_id": req_id, "de": self.zone, "type": type_place})
        reponses = self._attente.attendre(req_id, self.timeout_s)
        places = [p for r in reponses for p in r["places"]]
        return sorted(places, key=lambda c: (c["score"], c["id"]))

    def recevoir(self, topic, msg):
        self._attente.recevoir(msg["req_id"], msg)
