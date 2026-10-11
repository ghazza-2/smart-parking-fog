"""État des places d'une zone : anti-rebond, capteur muet, taux d'occupation."""
import threading


class Etats:
    def __init__(self, places, anti_rebond_s, capteur_timeout_s):
        self.places = places
        self.anti_rebond_s = anti_rebond_s
        self.capteur_timeout_s = capteur_timeout_s
        self._e = {}  # id -> [etat, depuis, dernier_vu]
        self._l = threading.Lock()

    def maj(self, pid, etat, now):
        with self._l:
            cur = self._e.get(pid)
            if cur is None or cur[0] != etat:
                self._e[pid] = [etat, now, now]
            else:
                cur[2] = now

    def effectif(self, pid, now):
        """'libre' | 'occupe' | 'inconnu' (capteur muet ou jamais vu)."""
        with self._l:
            cur = self._e.get(pid)
        if cur is None or now - cur[2] > self.capteur_timeout_s:
            return "inconnu"
        return cur[0]

    def stable(self, pid, now):
        with self._l:
            cur = self._e.get(pid)
        return cur is not None and now - cur[1] >= self.anti_rebond_s

    def taux_occupation(self, now):
        """Une place muette compte comme occupée, par prudence."""
        if not self.places:
            return 1.0
        occ = sum(1 for pid in self.places if self.effectif(pid, now) != "libre")
        return occ / len(self.places)

    def tous(self, now):
        return {pid: self.effectif(pid, now) for pid in self.places}
