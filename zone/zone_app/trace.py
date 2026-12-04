"""Trace des messages échangés entre nœuds (comme une capture réseau) : source, destination, type, contenu.

Chaque appel à un voisin produit deux lignes : la requête (source -> destination) puis la réponse
(destination -> source) avec sa durée. Les nœuds ne gardent que les derniers échanges, pour l'affichage.
"""
import threading
import time
from collections import deque

TYPES = {"/pair/gossip": "gossip", "/pair/recherche": "recherche", "/pair/verrou": "verrou"}


def decrire_requete(type_msg, p):
    if type_msg == "gossip":
        return f"heartbeat + gossip : {p.get('libres')}/{p.get('total')} places libres"
    if type_msg == "recherche":
        return (f"cherche une place « {p.get('type')} » · déjà visités {','.join(p.get('visites', []))} "
                f"· sauts restants {p.get('ttl')} · budget {p.get('budget_s', 0):.1f} s")
    return f"verrouiller {p.get('place_id')}" + (f" · reste à relayer {'➜'.join(p['chemin'])}" if p.get("chemin") else "")


def decrire_reponse(type_msg, rep):
    if rep is None:
        return "aucune réponse (injoignable ou trop lent)"
    if type_msg == "gossip":
        return f"{rep.get('libres')}/{rep.get('total')} places libres"
    if type_msg == "recherche":
        pl = rep.get("places", [])
        if not pl:
            return "aucune place disponible"
        return f"{len(pl)} place(s) : " + ", ".join(f"{c['id']} (via {'➜'.join(c['chemin'])})" for c in pl[:4])
    return "verrou accordé" if rep.get("ok") else "verrou refusé"


class Trace:
    def __init__(self, app_max=100, gossip_max=30):
        self._app, self._gossip = deque(maxlen=app_max), deque(maxlen=gossip_max)
        self._l = threading.Lock()
        self._n = 0

    def ajouter(self, entree):
        with self._l:
            self._n += 1
            entree["id"] = self._n
            (self._gossip if entree["type"] == "gossip" else self._app).append(entree)

    def liste(self):
        with self._l:
            return list(self._app) + list(self._gossip)


class TransportTrace:
    """Entoure un transport : même interface, mais enregistre chaque message envoyé et sa réponse."""

    def __init__(self, interne, trace, zone, horloge=time.time):
        self.interne, self.trace, self.zone, self.horloge = interne, trace, zone, horloge

    def poster(self, zone, chemin, payload, timeout_s):
        type_msg = TYPES.get(chemin, chemin)
        t0, m0 = self.horloge(), time.monotonic()
        self.trace.ajouter({"ts": t0, "src": self.zone, "dst": zone, "sens": "requete", "type": type_msg,
                            "req_id": payload.get("req_id"), "detail": decrire_requete(type_msg, payload),
                            "ok": True, "ms": None})
        rep = self.interne.poster(zone, chemin, payload, timeout_s)
        ms = (time.monotonic() - m0) * 1000
        refus = rep is None or (type_msg == "verrou" and not rep.get("ok"))
        self.trace.ajouter({"ts": t0 + ms / 1000, "src": zone, "dst": self.zone, "sens": "reponse",
                            "type": type_msg, "req_id": payload.get("req_id"),
                            "detail": decrire_reponse(type_msg, rep), "ok": not refus, "ms": round(ms, 1)})
        return rep
