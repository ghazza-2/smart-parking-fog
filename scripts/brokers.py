"""Envoi d'une commande au simulateur : chaque nœud a SON broker MQTT local (un par PC).

Adresses des brokers : variable BROKERS="A=hôte:port,B=hôte:port,C=hôte:port".
Par défaut (une seule machine, `make up`) : A=localhost:1883, B=localhost:1884, C=localhost:1885.
Une commande visant une zone ou une place (« saturer A », « depart B03 ») va au broker de CETTE zone ;
« auto » (sans cible) va à tous les brokers.
"""
import json
import os

import paho.mqtt.publish as publish

DEFAUT = "A=localhost:1883,B=localhost:1884,C=localhost:1885"


def brokers():
    res = {}
    for item in os.getenv("BROKERS", DEFAUT).split(","):
        zone, adresse = item.strip().split("=", 1)
        hote, _, port = adresse.rpartition(":")
        res[zone] = (hote, int(port))
    return res


def envoyer(msg, cible=None):
    """Publie `msg` sur le(s) broker(s) concerné(s) ; renvoie les zones atteintes."""
    b = brokers()
    zones = [cible[0]] if cible else list(b)
    for z in zones:
        if z not in b:
            raise SystemExit(f"aucun broker configuré pour la zone {z!r} (BROKERS)")
        hote, port = b[z]
        publish.single("parking/simulateur/commande", json.dumps(msg), qos=1, hostname=hote, port=port)
    return zones
