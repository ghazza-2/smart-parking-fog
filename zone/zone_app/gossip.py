"""Connaissance qu'un nœud a de SES VOISINS DIRECTS : vivants ? combien de places libres ?

Chaque nœud pousse périodiquement un message (heartbeat + gossip) à ses voisins ; le voisin répond avec
le sien. Une information trop ancienne fait considérer le voisin comme « inconnu » (donc non interrogé).
"""
import threading


class Pairs:
    def __init__(self, zone, heartbeat_timeout_s, gossip_peremption_s):
        self.zone = zone
        self.hb_timeout = heartbeat_timeout_s
        self.go_peremption = gossip_peremption_s
        self._hb = {}        # zone -> instant du dernier heartbeat
        self._go = {}        # zone -> (libres, total, instant)
        self._dernier = {}   # zone -> dernier statut notifié (pour `transitions`)
        self._l = threading.Lock()

    def heartbeat(self, zone, now):
        if zone == self.zone:
            return
        with self._l:
            self._hb[zone] = now

    def gossip(self, zone, libres, total, now):
        if zone == self.zone:
            return
        with self._l:
            self._go[zone] = (libres, total, now)

    def statut(self, zone, now):
        with self._l:
            t = self._hb.get(zone)
        return "vivante" if t is not None and now - t < self.hb_timeout else "inconnue"

    def libres(self, zone, now):
        """Places libres annoncées, ou None si rien / annonce périmée."""
        with self._l:
            g = self._go.get(zone)
        return g[0] if g is not None and now - g[2] <= self.go_peremption else None

    def a_interroger(self, zones, now, voisins_de=None, visites=()):
        """Voisins à interroger parmi `zones` : on écarte les muets.

        Un voisin qui annonce 0 place libre n'est écarté que s'il ne peut pas relayer la recherche vers un
        nœud pas encore visité (sinon on couperait l'accès aux zones situées derrière lui : A-B-C, B pleine).
        """
        res = []
        for z in zones:
            if self.statut(z, now) != "vivante":
                continue
            if self.libres(z, now) == 0:
                suite = [v for v in (voisins_de or {}).get(z, []) if v != z and v not in visites]
                if not suite:
                    continue
            res.append(z)
        return res

    def transitions(self, zones, now):
        """[(zone, ancien, nouveau)] pour les voisins dont le statut a changé depuis le dernier appel."""
        out = []
        for z in zones:
            nouveau = self.statut(z, now)
            with self._l:
                ancien = self._dernier.get(z)
                self._dernier[z] = nouveau
            if nouveau != ancien:
                out.append((z, ancien, nouveau))
        return out

    def vue(self, zones, now):
        """{zone: {statut, heartbeat_age, gossip: {libres, total, age} | None}} pour le tableau de bord."""
        out = {}
        for z in zones:
            with self._l:
                t, g = self._hb.get(z), self._go.get(z)
            out[z] = {"statut": self.statut(z, now),
                      "heartbeat_age": round(now - t, 1) if t is not None else None,
                      "gossip": None if g is None else {"libres": g[0], "total": g[1], "age": round(now - g[2], 1)}}
        return out


def resume_local(etats, verrous, now):
    """Places libres (capteur « libre » et non réservées) / total, pour le gossip."""
    libres = sum(1 for pid in etats.places
                 if etats.effectif(pid, now) == "libre" and not verrous.est_verrouillee(pid, now))
    return {"libres": libres, "total": len(etats.places)}
