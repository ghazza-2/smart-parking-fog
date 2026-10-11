"""Corrélateur requête/réponse : on ouvre une attente, on publie, on attend N réponses ou un timeout."""
import threading


class Attente:
    def __init__(self):
        self._d = {}
        self._l = threading.Lock()

    def ouvrir(self, cle, attendu):
        with self._l:
            self._d[cle] = {"ev": threading.Event(), "attendu": attendu, "vals": []}

    def recevoir(self, cle, valeur):
        with self._l:
            e = self._d.get(cle)
            if e is None:
                return
            e["vals"].append(valeur)
            if len(e["vals"]) >= e["attendu"]:
                e["ev"].set()

    def attendre(self, cle, timeout_s):
        with self._l:
            e = self._d.get(cle)
        if e is None:
            return []
        e["ev"].wait(timeout_s)
        with self._l:
            return self._d.pop(cle)["vals"]
