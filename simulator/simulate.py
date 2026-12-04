"""Simulateur de capteurs : publie l'état des places en MQTT (retenu + keepalive périodique).

Rien ne change au hasard : l'état de départ est fixé dans settings.yaml (simulation.occupees_au_depart) et une
place ne change que lorsqu'une demande lui est attribuée (le conducteur guidé s'y gare quelques secondes après),
ou sur commande (départ d'un véhicule, zone saturée...). Voir sim_core.py.

Il se connecte au broker MQTT LOCAL de son PC (celui de son nœud de zone), jamais à celui d'un autre PC.
Commandes MQTT (topic parking/simulateur/commande, voir scripts/sim_cmd.py).
Variables : ZONES (ex. "A,B"), INTERVALLE_S (0.5), KEEPALIVE_S (10).
"""
import logging
import os
import time

from common import topics
from common.config import charger_parking, charger_settings
from common.mqtt_client import Bus
from sim_core import Simulation

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("simulateur")


def main():
    zones = [z for z in os.getenv("ZONES", "A,B,C").split(",") if z]
    intervalle = float(os.getenv("INTERVALLE_S", "0.5"))
    keepalive = float(os.getenv("KEEPALIVE_S", "10"))
    parking = charger_parking()
    ids = sorted(pid for pid, p in parking["places"].items() if p["zone"] in zones)
    cfg = charger_settings().get("simulation", {})
    sim = Simulation(parking["places"], ids, cfg.get("occupees_au_depart", []), cfg.get("delai_arrivee_guidee_s", 8))

    bus = Bus("simulateur-" + "-".join(zones))

    def pub(pid, **cause):  # `cause` : pourquoi l'état a changé (affiché dans le tableau de bord)
        bus.publish(topics.telemetrie(parking["places"][pid]["zone"], pid),
                    {"etat": sim.etat_de(pid), "ts": time.time(), **cause}, retain=True)

    def publier(evenements):
        for e in evenements:
            if e["pid"] in ids:  # chaque simulateur ne gère que ses zones
                pub(e["pid"], **{k: v for k, v in e.items() if k not in ("pid", "etat")})
                log.info("%s -> %s", e["pid"], e)

    def on_attribution(topic, msg):  # le nœud de zone a verrouillé une de nos places : le conducteur va s'y garer
        if msg.get("place") in ids:
            sim.attendre(msg["place"], msg.get("type", "standard"), time.time())
            log.info("place %s attribuée (%s) : conducteur en route", msg["place"], msg.get("type"))

    def on_commande(topic, msg):
        try:
            publier(sim.appliquer(msg, time.time()))
        except (ValueError, KeyError) as e:
            log.warning("commande ignorée %s : %s", msg, e)
            return
        log.info("commande appliquée : %s", msg)

    bus.on(topics.SIM_COMMANDE, on_commande)
    for z in zones:
        bus.on(topics.attribution(z), on_attribution)
    bus.start()
    for pid in ids:
        pub(pid)

    dernier_keepalive = time.time()
    while True:
        now = time.time()
        publier(sim.tick(now))
        if now - dernier_keepalive > keepalive:  # un capteur réel émet périodiquement
            for p in sim.a_republier():
                pub(p)
            dernier_keepalive = now
        time.sleep(intervalle)


if __name__ == "__main__":
    main()
