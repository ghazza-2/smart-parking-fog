"""Journal des changements d'état des places du nœud (avec la cause), pour le tableau de bord."""
import threading
from collections import deque

NOMS = {"standard": "standard", "pmr": "PMR", "electrique": "électrique", "personnel": "du personnel"}


def expliquer(pid, m):
    """Phrase qui explique pourquoi la place a changé d'état."""
    t, c = NOMS.get(m.get("type"), m.get("type") or ""), m.get("cause")
    if c == "arrivee_guidee":
        return f"Un véhicule {t} guidé par le système s’est garé en {pid} (place attribuée par le système)."
    if c == "depart_manuel":
        return f"Le véhicule {t} a quitté {pid} (départ simulé depuis le tableau de bord)."
    if c == "commande":
        return f"{pid} change d’état suite à une commande de test (saturation, libération ou retour à l’état de départ)."
    return f"{pid} : changement d’état."


class Journal:
    def __init__(self, maxlen=40):
        self._ev = deque(maxlen=maxlen)   # le plus récent en premier
        self._derniere = {}               # place -> dernière explication
        self._l = threading.Lock()

    def enregistrer(self, pid, m, now):
        """`cause` n'est présent que sur un vrai changement ; on ignore les vieux messages retenus rejoués."""
        if not m.get("cause") or abs(now - m.get("ts", now)) >= 30:
            return
        texte = expliquer(pid, m)
        with self._l:
            self._derniere[pid] = texte
            self._ev.appendleft({"ts": now, "place": pid, "etat": m["etat"], "cause": m["cause"], "texte": texte})

    def derniere(self, pid):
        with self._l:
            return self._derniere.get(pid)

    def evenements(self):
        with self._l:
            return list(self._ev)
