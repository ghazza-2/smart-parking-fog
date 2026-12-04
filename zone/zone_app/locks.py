"""Verrous de places avec expiration (le nœud propriétaire de la place tranche)."""
import threading


class Verrous:
    def __init__(self):
        self._v = {}
        self._l = threading.Lock()

    def est_verrouillee(self, pid, now):
        with self._l:
            exp = self._v.get(pid)
        return exp is not None and exp > now

    def prendre(self, pid, ttl_s, now):
        with self._l:
            exp = self._v.get(pid)
            if exp is not None and exp > now:
                return False
            self._v[pid] = now + ttl_s
            return True

    def liberer(self, pid):
        """La voiture s'est garée (capteur « occupe ») : la réservation est terminée."""
        with self._l:
            self._v.pop(pid, None)
