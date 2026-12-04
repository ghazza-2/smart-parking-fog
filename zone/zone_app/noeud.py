"""Nœud fog d'une zone : un nœud = un PC. Il décide seul pour ses clients et parle à ses voisins directs.

  1. un client demande une place à ce nœud (via l'interface d'entrée ou directement) ;
  2. si le nœud a des places adaptées, il choisit la meilleure et verrouille ;
  3. sinon il interroge ses voisins directs ; un voisin sans place interroge à son tour SES voisins
     (A -> B -> C ...) ; les candidats remontent le chemin inverse, le verrou est relayé le long du chemin.
"""
import logging
import threading
import time
import uuid
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor

from common.config import bornes
from common.decision import classer
from zone_app.candidates import lister_candidats
from zone_app.gossip import Pairs, resume_local
from zone_app.journal import Journal
from zone_app.locks import Verrous
from zone_app.neighbors import Voisins
from zone_app.sensors import Etats
from zone_app.trace import Trace, TransportTrace

log = logging.getLogger("noeud")


class Noeud:
    def __init__(self, zone, parking, st, predicteur, transport, on_attribution=None, horloge=time.time):
        self.zone, self.st, self.predicteur = zone, st, predicteur
        self.horloge = horloge
        self.trace = Trace()
        self.transport = TransportTrace(transport, self.trace, zone, horloge)   # journalise chaque message envoyé
        self.debut = horloge()
        self.on_attribution = on_attribution   # callback(place_id, type) : prévient le simulateur local
        self.places = {pid: p for pid, p in parking["places"].items() if p["zone"] == zone}
        self.bornes = bornes(parking["places"])
        self.voisins_de = {z: c["voisins"] for z, c in parking["zones"].items()}
        self.etats = Etats(self.places, st["anti_rebond_s"], st["capteur_timeout_s"])
        self.verrous = Verrous()
        self.journal = Journal()
        self.pairs = Pairs(zone, st["heartbeat_timeout_s"], st["gossip_peremption_s"])
        self.voisins = Voisins(zone, self.voisins_de[zone], self.pairs, self.transport, self.voisins_de,
                               st["timeouts"].get("marge_saut_s", 0.4), st["timeouts"]["verrou_s"])
        self.historique = deque(maxlen=30)   # décisions prises par CE nœud, la plus récente en premier
        self.compteurs = Counter()
        self.dernier = {"message": "En attente d'un véhicule", "ts": None}
        self._vus = {}                       # req_id -> instant (une recherche n'est traitée qu'une fois)
        self._l = threading.Lock()

    # --- capteurs ----------------------------------------------------------------------------------
    def maj_telemetrie(self, pid, msg):
        if pid not in self.places:
            return
        now = self.horloge()
        self.compteurs["telemetrie"] += 1
        self.etats.maj(pid, msg["etat"], now)
        if msg["etat"] == "occupe":      # la voiture s'est garée : la réservation est terminée
            self.verrous.liberer(pid)
        self.journal.enregistrer(pid, msg, now)

    def candidats_locaux(self, type_place, now):
        liste = lister_candidats(self.zone, self.places, self.etats, self.verrous, type_place,
                                 self.st["poids"], self.bornes, now)
        return [{**c, "chemin": [self.zone]} for c in liste]

    # --- heartbeat + gossip avec les voisins directs ---------------------------------------------------
    def resume(self):
        return {"de": self.zone, **resume_local(self.etats, self.verrous, self.horloge())}

    def recevoir_gossip(self, msg):
        now = self.horloge()
        self.compteurs["gossip_recu"] += 1
        self.pairs.heartbeat(msg["de"], now)
        self.pairs.gossip(msg["de"], msg["libres"], msg["total"], now)
        return self.resume()

    def envoyer_gossip(self):
        """Pousse notre résumé à chaque voisin direct ; sa réponse contient le sien (échange dans les 2 sens)."""
        voisins = self.voisins.voisins
        if not voisins:
            return
        corps, timeout = self.resume(), min(1.5, self.st["heartbeat_timeout_s"] / 3)
        with ThreadPoolExecutor(max_workers=len(voisins)) as ex:
            reps = list(ex.map(lambda v: self.transport.poster(v, "/pair/gossip", corps, timeout), voisins))
        now = self.horloge()
        for v, rep in zip(voisins, reps):
            if rep:
                self.compteurs["gossip_envoye"] += 1
                self.pairs.heartbeat(v, now)
                self.pairs.gossip(v, rep["libres"], rep["total"], now)
        for z, ancien, nouveau in self.pairs.transitions(voisins, now):
            log.info("voisin %s : %s -> %s", z, ancien or "?", nouveau)

    # --- messages venant d'un voisin ---------------------------------------------------------------
    def _premiere_fois(self, req_id, now):
        with self._l:
            self._vus = {r: t for r, t in self._vus.items() if now - t < 60}
            if req_id in self._vus:
                return False
            self._vus[req_id] = now
            return True

    def traiter_recherche(self, msg):
        """Un voisin cherche une place. Réponse locale si possible ; sinon on interroge NOS voisins."""
        now = self.horloge()
        self.compteurs["recherche_recue"] += 1
        if not self._premiere_fois(msg["req_id"], now):
            return {"zone": self.zone, "places": []}
        type_place = msg.get("type", "standard")
        places = self.candidats_locaux(type_place, now)
        if not places:
            suite = self.voisins.chercher(msg["req_id"], type_place, msg.get("visites", []),
                                          msg.get("budget_s", 0), msg.get("ttl", 0), now)
            places = [{**c, "chemin": [self.zone] + c["chemin"]} for c in suite]
        return {"zone": self.zone, "places": places}

    def traiter_verrou(self, msg):
        """Verrou demandé par un voisin : on le prend si la place est à nous, sinon on le relaie plus loin."""
        self.compteurs["verrou_recu"] += 1
        chemin = msg.get("chemin", [])
        if not chemin:
            return {"ok": self._verrou_local(msg["place_id"], msg["ttl"], msg.get("type", "standard"))}
        return {"ok": self.voisins.verrouiller(chemin, msg["req_id"], msg["place_id"], msg["ttl"],
                                               msg.get("type", "standard"))}

    def _verrou_local(self, pid, ttl_s, type_place):
        now = self.horloge()
        ok = pid in self.places and self.etats.effectif(pid, now) == "libre" \
            and self.verrous.prendre(pid, ttl_s, now)
        if ok and self.on_attribution:
            self.on_attribution(pid, type_place)
        return ok

    # --- demande d'un client -----------------------------------------------------------------------
    def _afficher(self, message, **extra):
        self.dernier = {"message": message, "ts": self.horloge(), **extra}

    def _verrouiller(self, req_id, c, type_place):
        if c["chemin"] == [self.zone]:
            return self._verrou_local(c["id"], self.st["verrou_ttl_s"], type_place)
        return self.voisins.verrouiller(c["chemin"], req_id, c["id"], self.st["verrou_ttl_s"], type_place)

    def _attribuer(self, zone_souhaitee, type_place):
        t = self.st["timeouts"]
        # Si tous les verrous tentés échouent (autres conducteurs arrivés en même temps), on refait une
        # recherche à jour : les places déjà verrouillées ne sont plus proposées.
        for _ in range(self.st.get("tours_verrou", 3)):
            req_id = uuid.uuid4().hex[:8]
            now = self.horloge()
            candidats = self.candidats_locaux(type_place, now)
            if not candidats:   # on ne peut pas répondre seul : on demande à nos voisins directs
                candidats = self.voisins.chercher(req_id, type_place, [], t["recherche_s"],
                                                  self.st.get("max_sauts", 4), now)
            classes = classer(candidats, zone_souhaitee, self.predicteur,
                              self.st["poids"]["occ_prevue"], self.st["penalite_voisin"])
            if not classes:
                self._afficher("Parking complet")
                return {"statut": "complet", "req_id": req_id}
            for c in classes[: self.st["essais_verrou"]]:
                if self._verrouiller(req_id, c, type_place):
                    msg = f"Zone {c['zone']}, place {c['id']}"
                    self._afficher(msg, zone=c["zone"], place=c["id"], type=type_place)
                    return {"statut": "ok", "req_id": req_id, "zone": c["zone"], "place": c["id"],
                            "score_final": c["score_final"], "chemin": c["chemin"],
                            "via_voisins": c["zone"] != self.zone,
                            "hors_zone_souhaitee": c["zone"] != zone_souhaitee, "affichage": msg}
        self._afficher("Veuillez réessayer")
        return {"statut": "echec_verrou", "req_id": req_id}

    def attribuer(self, type_place, zone_souhaitee=None):
        """Décision complète pour un client : choix de la place, verrou, trace pour le tableau de bord."""
        zs = zone_souhaitee or self.zone
        self.compteurs["demande_client"] += 1
        r = self._attribuer(zs, type_place)
        self.historique.appendleft({
            "ts": self.horloge(), "noeud": self.zone, "zone_souhaitee": zs, "type": type_place,
            "statut": r["statut"], "zone": r.get("zone"), "place": r.get("place"),
            "score_final": r.get("score_final"), "hors_zone": r.get("hors_zone_souhaitee"),
            "chemin": r.get("chemin")})
        return r

    # --- vue du nœud (lue par l'interface d'entrée) -------------------------------------------------------
    def etat(self):
        now = self.horloge()
        places = {}
        for pid, e in self.etats.tous(now).items():
            places[pid] = {"etat": e, "reservee": e == "libre" and self.verrous.est_verrouillee(pid, now),
                           "derniere": self.journal.derniere(pid)}
        return {"zone": self.zone, "ts": now, "depuis_s": round(now - self.debut), "places": places, **resume_local(self.etats, self.verrous, now),
                "voisins": self.pairs.vue(self.voisins.voisins, now), "historique": list(self.historique),
                "evenements": self.journal.evenements(), "trace": self.trace.liste(), "compteurs": dict(self.compteurs),
                "message": self.dernier["message"]}
