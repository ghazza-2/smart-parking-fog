"""Vue d'ensemble pour le tableau de bord, construite uniquement à partir des vrais messages MQTT
(télémétrie des capteurs, heartbeats, gossip) et des verrous accordés. Aucune donnée fictive."""
import threading
from collections import Counter, deque

NOMS = {"standard": "standard", "pmr": "PMR", "electrique": "électrique", "personnel": "du personnel"}


def expliquer(pid, m):
    """Phrase qui explique pourquoi la place a changé d'état."""
    t, c = NOMS.get(m.get("type"), m.get("type") or ""), m.get("cause")
    if c == "arrivee_guidee":
        return f"Un véhicule {t} guidé par le système s’est garé en {pid} (place attribuée à l’entrée)."
    if c == "depart_manuel":
        return f"Le véhicule {t} a quitté {pid} (départ simulé depuis le tableau de bord)."
    if c == "commande":
        return f"{pid} change d’état suite à une commande de test (saturation, libération ou retour à l’état de départ)."
    return f"{pid} : changement d’état."


class EtatParking:
    def __init__(self, capteur_timeout_s):
        self.timeout = capteur_timeout_s
        self._vu = {}        # place -> (etat, instant de réception)
        self._verrou = {}    # place -> instant d'expiration du verrou accordé
        self._derniere = {}  # place -> dernière explication de changement
        self.journal = deque(maxlen=40)   # changements d'état expliqués, le plus récent en premier
        self._hb = {}        # zone -> instant du dernier heartbeat
        self._gossip = {}    # zone -> (libres, total, instant)
        self.compteurs = Counter()
        self.debut = None
        self._l = threading.Lock()

    def telemetrie(self, pid, m, now):
        """m : message du capteur {etat, ts, cause?, type?, sejour_min?}."""
        with self._l:
            self.debut = self.debut or now
            self.compteurs["telemetrie"] += 1
            self._vu[pid] = (m["etat"], now)
            if m["etat"] == "occupe":      # la voiture s'est garée : la réservation est terminée
                self._verrou.pop(pid, None)
            # `cause` n'est présent que sur un vrai changement ; on ignore les vieux retenus rejoués.
            if m.get("cause") and abs(now - m.get("ts", now)) < 30:
                texte = expliquer(pid, m)
                self._derniere[pid] = texte
                self.journal.appendleft({"ts": now, "place": pid, "etat": m["etat"], "cause": m["cause"], "texte": texte})

    def heartbeat(self, zone, now):
        with self._l:
            self.compteurs["heartbeat"] += 1
            self._hb[zone] = now

    def gossip(self, zone, libres, total, now):
        with self._l:
            self.compteurs["gossip"] += 1
            self._gossip[zone] = (libres, total, now)

    def verrou_accorde(self, pid, ttl_s, now):
        with self._l:
            self._verrou[pid] = now + ttl_s

    def vue(self, ids, now):
        """{place: {etat: libre|occupe|inconnu, reservee, derniere}} ; capteur muet ou jamais vu = inconnu."""
        with self._l:
            vu, verrou, der = dict(self._vu), dict(self._verrou), dict(self._derniere)
        res = {}
        for pid in ids:
            e = vu.get(pid)
            etat = e[0] if e and now - e[1] <= self.timeout else "inconnu"
            res[pid] = {"etat": etat, "reservee": etat == "libre" and verrou.get(pid, 0) > now, "derniere": der.get(pid)}
        return res

    def echanges(self, zones, now):
        """Échanges observés entre nœuds : âge du dernier heartbeat / gossip par zone + volumes de messages."""
        with self._l:
            hb, go, cpt, debut = dict(self._hb), dict(self._gossip), dict(self.compteurs), self.debut
        out = {}
        for z in zones:
            g = go.get(z)
            out[z] = {"heartbeat_age": round(now - hb[z], 1) if z in hb else None,
                      "gossip": None if g is None else {"libres": g[0], "total": g[1], "age": round(now - g[2], 1)}}
        return {"zones": out, "compteurs": cpt, "depuis_s": round(now - debut) if debut else 0}
