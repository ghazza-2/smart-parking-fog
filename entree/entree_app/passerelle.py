"""Nœud d'entrée = passerelle d'affichage. AUCUNE décision : il n'a ni modèle, ni score, ni verrou, ni broker.

  - il transmet la demande du conducteur au nœud de la zone choisie (qui décide seul) ;
  - si ce nœud est hors ligne, il transmet à un voisin direct de cette zone ;
  - il interroge périodiquement chaque nœud (GET /api/etat) pour afficher UNE vue d'ensemble.
Si l'entrée tombe, les nœuds continuent de fonctionner et de s'échanger leurs places.
"""
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

INCONNUE = {"etat": "inconnu", "reservee": False, "derniere": None}


class Passerelle:
    def __init__(self, parking, urls, st, http, horloge=time.time):
        self.parking, self.urls, self.st, self.http, self.horloge = parking, urls, st, http, horloge
        self.debut = horloge()
        self.dernier = {"message": "En attente d'un véhicule", "ts": None}
        self.trace = deque(maxlen=60)   # messages entre l'entrée et les nœuds
        self.indisponibles = []     # demandes qu'aucun nœud n'a pu traiter
        self._cache = {}            # zone -> (état du nœud, instant de réception)
        self._l = threading.Lock()

    # --- interrogation des nœuds ---------------------------------------------------------------------
    def rafraichir(self):
        zones = list(self.urls)
        with ThreadPoolExecutor(max_workers=max(1, len(zones))) as ex:
            reps = list(ex.map(lambda z: self.http.lire(self.urls[z] + "/api/etat", 1.0), zones))
        now = self.horloge()
        with self._l:
            for z, rep in zip(zones, reps):
                if rep:
                    self._cache[z] = (rep, now)

    def _etats(self, now):
        """{zone: état du nœud} pour les nœuds qui ont répondu récemment (sinon absents = hors ligne)."""
        with self._l:
            cache = dict(self._cache)
        return {z: e for z, (e, t) in cache.items() if now - t < self.st["heartbeat_timeout_s"]}

    def zones_en_ligne(self):
        e = self._etats(self.horloge())
        return {z: z in e for z in self.parking["zones"]}

    # --- relais vers les nœuds -----------------------------------------------------------------------
    def demande(self, zone, type_place):
        """Renvoie (réponse du nœud, None) ou (None, message d'erreur)."""
        en_ligne = self.zones_en_ligne()
        ordre = [zone] + [v for v in self.parking["zones"][zone]["voisins"]]
        ordre += [z for z in self.parking["zones"] if z not in ordre]
        for z in ordre:
            if z not in self.urls or not en_ligne.get(z):
                continue
            detail = f"demande de place « {type_place} », zone choisie {zone}"
            if z != zone:
                detail += f" · nœud {zone} hors ligne, transmis à son voisin {z}"
            t0 = self.horloge()
            self._tracer(t0, "Entrée", z, "requete", None, detail, True)
            rep = self.http.poster(self.urls[z] + "/api/demande", {"type": type_place, "zone_souhaitee": zone},
                                   self.st["timeouts"].get("demande_s", 15.0))
            if rep is None:
                self._tracer(self.horloge(), z, "Entrée", "reponse", None, "aucune réponse", False)
                continue
            self._tracer(self.horloge(), z, "Entrée", "reponse", rep.get("req_id"),
                         rep.get("affichage") or self._message(rep), rep.get("statut") == "ok")
            self.dernier = {"message": rep.get("affichage") or self._message(rep), "ts": self.horloge()}
            return rep, None
        self.dernier = {"message": "Service indisponible", "ts": self.horloge()}
        self.indisponibles.insert(0, {"ts": self.horloge(), "noeud": None, "zone_souhaitee": zone,
                                      "type": type_place, "statut": "indisponible"})
        del self.indisponibles[30:]
        return None, "aucun nœud disponible"

    def _tracer(self, ts, src, dst, sens, req_id, detail, ok):
        self.trace.append({"ts": ts, "src": src, "dst": dst, "sens": sens, "type": "demande", "req_id": req_id,
                           "detail": detail, "ok": ok, "ms": None})

    @staticmethod
    def _message(rep):
        return {"complet": "Parking complet", "echec_verrou": "Veuillez réessayer"}.get(rep.get("statut"), "")

    def depart(self, place):
        zone = self.parking["places"][place]["zone"]
        if zone not in self.urls:
            return False
        return self.http.poster(self.urls[zone] + "/api/depart", {"place": place}, 3.0) is not None

    # --- vue d'ensemble -----------------------------------------------------------------------------
    def vue(self):
        now = self.horloge()
        etats = self._etats(now)
        places = {}
        for pid, p in self.parking["places"].items():
            e = etats.get(p["zone"])
            places[pid] = (e or {}).get("places", {}).get(pid, INCONNUE)
        historique = sorted([d for e in etats.values() for d in e["historique"]] + self.indisponibles,
                            key=lambda d: -d["ts"])[:30]
        evenements = sorted((j for e in etats.values() for j in e["evenements"]), key=lambda j: -j["ts"])[:40]
        with self._l:
            cache = dict(self._cache)
        trace = list(self.trace)
        for z, e in etats.items():
            decalage = cache[z][1] - e["ts"]   # horloge de l'entrée - horloge du nœud (PC pas synchronisés)
            trace += [{**m, "ts": m["ts"] + decalage} for m in e.get("trace", [])]
        trace.sort(key=lambda m: m["ts"])
        applicatif = [m for m in trace if m["type"] != "gossip"][-100:]
        gossip = [m for m in trace if m["type"] == "gossip"][-60:]
        trace = sorted(applicatif + gossip, key=lambda m: m["ts"])
        liens, compteurs = [], {}
        for z, e in etats.items():
            for v, info in e["voisins"].items():
                liens.append({"de": z, "vers": v, **info})
            for k, n in e["compteurs"].items():
                compteurs[k] = compteurs.get(k, 0) + n
        return {"ts": now, "zones": self.zones_en_ligne(), "places": places, "historique": historique,
                "message": self.dernier["message"], "evenements": evenements, "trace": trace,
                "echanges": {"liens": liens, "compteurs": compteurs,
                             "depuis_s": max((e.get("depuis_s", 0) for e in etats.values()), default=0),
                             "seuils": {"heartbeat_s": self.st["heartbeat_timeout_s"],
                                        "gossip_s": self.st["gossip_peremption_s"]}}}
