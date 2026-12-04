"""Échanges avec les voisins DIRECTS : recherche en cascade de places et relais de verrou.

Un nœud ne parle qu'à ses voisins directs. Si un voisin ne peut pas répondre non plus, c'est lui qui
interroge ses propres voisins (A -> B -> C ...), sans jamais revenir sur un nœud déjà visité.
"""
import time
from concurrent.futures import ThreadPoolExecutor, wait

MIN_UTILE_S = 0.3   # sous ce budget restant, inutile de propager la recherche plus loin


class Voisins:
    def __init__(self, zone, voisins, pairs, transport, voisins_de=None, marge_s=0.4, verrou_s=1.5):
        self.zone, self.voisins, self.pairs, self.transport = zone, list(voisins), pairs, transport
        self.voisins_de = voisins_de or {}
        self.marge_s, self.verrou_s = marge_s, verrou_s

    # --- recherche ---------------------------------------------------------------------------------
    def chercher(self, req_id, type_place, visites, budget_s, ttl, now=None):
        """Interroge les voisins directs (vivants, pas encore visités) et renvoie leurs places candidates.

        Chaque place porte `chemin` : la suite de nœuds depuis le voisin interrogé jusqu'au propriétaire
        de la place (ex. ["B", "C"]), utilisée ensuite pour relayer le verrou de proche en proche.
        """
        now = time.time() if now is None else now
        sous_budget = budget_s - self.marge_s
        if ttl <= 0 or sous_budget < MIN_UTILE_S:
            return []
        deja = set(visites) | {self.zone}
        cibles = self.pairs.a_interroger([v for v in self.voisins if v not in deja], now,
                                         self.voisins_de, deja)
        if not cibles:
            return []
        corps = {"req_id": req_id, "de": self.zone, "type": type_place,
                 "visites": sorted(deja | set(cibles)), "budget_s": sous_budget, "ttl": ttl - 1}
        ex = ThreadPoolExecutor(max_workers=len(cibles))
        futs = [ex.submit(self.transport.poster, z, "/pair/recherche", corps, sous_budget) for z in cibles]
        faits, _ = wait(futs, timeout=sous_budget + 0.2)
        ex.shutdown(wait=False, cancel_futures=True)
        places = []
        for f in faits:
            rep = f.result()
            if rep:
                places.extend(rep.get("places", []))
        return sorted(places, key=lambda c: (c["score"], c["id"]))

    # --- verrou ------------------------------------------------------------------------------------
    def verrouiller(self, chemin, req_id, place_id, ttl_s, type_place):
        """Demande le verrou au propriétaire de la place, en passant de voisin en voisin le long de `chemin`."""
        if not chemin or chemin[0] not in self.voisins:
            return False
        corps = {"req_id": req_id, "de": self.zone, "place_id": place_id, "ttl": ttl_s,
                 "type": type_place, "chemin": chemin[1:]}
        rep = self.transport.poster(chemin[0], "/pair/verrou", corps, self.verrou_s * len(chemin))
        return bool(rep and rep.get("ok"))
