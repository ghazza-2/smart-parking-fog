"""Appels HTTP/JSON minimalistes (bibliothèque standard) : nœud <-> nœud voisin, entrée <-> nœud."""
import json
import logging
import urllib.error
import urllib.request

log = logging.getLogger("http")


def _appel(url, donnees, timeout_s):
    corps = None if donnees is None else json.dumps(donnees).encode()
    req = urllib.request.Request(url, data=corps, headers={"Content-Type": "application/json"},
                                 method="GET" if donnees is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=max(0.05, timeout_s)) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.debug("%s injoignable ou en erreur (%s)", url, e)
        return None


def poster(url, donnees, timeout_s):
    """POST JSON. Renvoie la réponse décodée, ou None si injoignable, en erreur HTTP ou trop lente."""
    return _appel(url, donnees, timeout_s)


def lire(url, timeout_s):
    """GET JSON. Même convention que `poster`."""
    return _appel(url, None, timeout_s)


def lire_urls(brut):
    """Format « B=http://hôte:8100,C=http://... » -> {"B": "http://hôte:8100", ...}."""
    return dict(p.strip().split("=", 1) for p in (brut or "").replace(";", ",").split(",") if "=" in p)
