"""Transport pair-à-pair : appel HTTP direct vers un nœud voisin (pas de broker, pas d'intermédiaire)."""
import logging

from common import httpjson

log = logging.getLogger("transport")


class HttpTransport:
    def __init__(self, urls):
        self.urls = urls   # {zone voisine: "http://hôte:port"}

    def poster(self, zone, chemin, payload, timeout_s):
        """POST JSON vers le nœud `zone`. Renvoie la réponse (dict), ou None si injoignable / en erreur."""
        base = self.urls.get(zone)
        if base is None:
            log.warning("aucune adresse configurée pour le voisin %s", zone)
            return None
        return httpjson.poster(base.rstrip("/") + chemin, payload, timeout_s)
