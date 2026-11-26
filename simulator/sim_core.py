"""Logique du simulateur (sans réseau, testable). AUCUN changement aléatoire ni spontané.

L'état des places est déterministe :
  - au départ : seules les places listées dans `simulation.occupees_au_depart` (settings.yaml) sont occupées ;
  - une place change d'état UNIQUEMENT dans ces cas :
      arrivee_guidee : une demande a été faite, le système a attribué la place (message d'affichage) ;
                       le conducteur la rejoint après `delai_arrivee_guidee_s` puis se gare -> « occupe » ;
      depart_manuel  : vous demandez le départ du véhicule (clic sur la place dans le tableau de bord,
                       ou `sim_cmd.py depart A03`) -> « libre » ;
      commande       : cas de test (saturer / liberer une zone, auto = retour à l'état de départ).
"""
import threading


class Simulation:
    def __init__(self, places, ids, occupees_au_depart=(), delai_guide_s=8.0):
        self.ids = list(ids)
        self.zone_de = {pid: places[pid]["zone"] for pid in self.ids}
        self.type_de = {pid: places[pid].get("type", "standard") for pid in self.ids}
        self.initiales = set(occupees_au_depart) & set(self.ids)
        self.delai_guide_s = float(delai_guide_s)
        self.saturees, self.muets = set(), set()   # zones forcées pleines ; places au capteur muet
        self.attendus = {}                          # place -> (instant d'arrivée, type du véhicule)
        self.etat = {}
        self._l = threading.RLock()
        self.initialiser()

    def initialiser(self):
        with self._l:
            self.etat = {pid: ("occupe" if pid in self.initiales else "libre") for pid in self.ids}
            self.attendus = {}

    def attendre(self, pid, typ, now):
        """Le système vient d'attribuer `pid` : le conducteur s'y gare dans `delai_guide_s` secondes."""
        with self._l:
            if pid in self.etat:
                self.attendus[pid] = (now + self.delai_guide_s, typ)

    def _pids(self, cible):
        if cible in set(self.zone_de.values()):
            return [p for p in self.ids if self.zone_de[p] == cible]
        if cible in self.zone_de:
            return [cible]
        raise ValueError(f"cible inconnue : {cible!r}")

    def tick(self, now):
        """Fait arriver les conducteurs guidés. Renvoie les changements d'état [{pid, etat, cause, type}]."""
        ev = []
        with self._l:
            for pid in sorted(self.attendus):
                t_arr, typ = self.attendus[pid]
                if t_arr > now:
                    continue
                del self.attendus[pid]
                if pid not in self.muets and self.zone_de[pid] not in self.saturees and self.etat[pid] == "libre":
                    self.etat[pid] = "occupe"
                    ev.append({"pid": pid, "etat": "occupe", "cause": "arrivee_guidee", "type": typ})
        return ev

    def appliquer(self, cmd, now=None):
        """Applique une commande ; renvoie les changements à publier tout de suite [{pid, etat, cause?, type?}]."""
        with self._l:
            nom = cmd.get("cmd")
            if nom == "saturer":
                self.saturees.add(cmd["zone"])
                return self._poser([p for p in self._pids(cmd["zone"]) if p not in self.muets], "occupe", "commande")
            if nom == "liberer":  # la zone retrouve son état de départ
                pids = self._pids(cmd["zone"])
                self.saturees.discard(cmd["zone"])
                return [e for p in pids if p not in self.muets
                        for e in self._poser([p], "occupe" if p in self.initiales else "libre", "commande")]
            if nom == "depart":
                pid = self._pids(cmd["cible"])
                if len(pid) != 1:
                    raise ValueError("« depart » vise une place, pas une zone")
                if pid[0] in self.muets or self.etat[pid[0]] != "occupe":
                    return []
                return self._poser(pid, "libre", "depart_manuel")
            if nom == "muet":
                self.muets.update(self._pids(cmd["cible"]))
                return []
            if nom == "parler":
                pids = self._pids(cmd["cible"])
                self.muets.difference_update(pids)
                return [{"pid": p, "etat": self.etat[p]} for p in pids]
            if nom == "auto":
                self.saturees.clear()
                self.muets.clear()
                self.initialiser()
                return [{"pid": p, "etat": self.etat[p], "cause": "commande"} for p in self.ids]
            raise ValueError(f"commande inconnue : {nom!r}")

    def _poser(self, pids, etat, cause):
        ev = []
        for p in pids:
            if self.etat[p] != etat or cause == "commande":
                self.etat[p] = etat
                ev.append({"pid": p, "etat": etat, "cause": cause, "type": self.type_de[p]})
        return ev

    def a_republier(self):
        """Keepalive : toutes les places dont le capteur n'est pas muet."""
        with self._l:
            return [p for p in self.ids if p not in self.muets]

    def etat_de(self, pid):
        with self._l:
            return self.etat[pid]
