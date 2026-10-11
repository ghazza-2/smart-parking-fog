"""Nœud de zone : capteurs -> état -> candidats -> réponse à l'entrée / aux voisins -> verrou."""
import logging
import os
import time

from common import topics
from common.config import bornes, charger_parking, charger_settings
from common.mqtt_client import Bus
from zone_app.candidates import lister_candidats
from zone_app.locks import Verrous
from zone_app.neighbors import Voisins
from zone_app.sensors import Etats

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("zone")


def main():
    zone = os.environ["ZONE_ID"]
    parking, st = charger_parking(), charger_settings()
    places = {pid: p for pid, p in parking["places"].items() if p["zone"] == zone}
    b = bornes(parking["places"])
    etats = Etats(places, st["anti_rebond_s"], st["capteur_timeout_s"])
    verrous = Verrous()
    bus = Bus(f"zone-{zone}")
    voisins = Voisins(bus, zone, parking["zones"][zone]["voisins"], st["timeouts"]["voisins_s"])

    def mes_candidats(type_place):
        return lister_candidats(zone, places, etats, verrous, type_place, st["poids"], b, time.time())

    def on_telemetrie(topic, msg):
        pid = topic.rsplit("/", 1)[-1]
        if pid in places:
            etats.maj(pid, msg["etat"], time.time())

    def on_demande(topic, msg):  # entrée -> zone (thread : peut attendre les voisins)
        type_place = msg.get("type", "standard")
        liste, via = mes_candidats(type_place), False
        if not liste:
            liste, via = voisins.interroger(msg["req_id"], type_place), True
        bus.publish(topics.reponse(zone),
                    {"req_id": msg["req_id"], "zone": zone, "via_voisins": via, "places": liste})

    def on_voisin_demande(topic, msg):  # une zone voisine pleine nous interroge
        bus.publish(topics.voisin_reponse(msg["de"]),
                    {"req_id": msg["req_id"], "zone": zone,
                     "places": mes_candidats(msg.get("type", "standard"))})

    def on_verrou(topic, msg):
        pid, now = msg["place_id"], time.time()
        ok = pid in places and etats.effectif(pid, now) == "libre" \
            and verrous.prendre(pid, msg["ttl"], now)
        bus.publish(topics.verrou_ack(zone), {"req_id": msg["req_id"], "place_id": pid, "ok": ok})

    bus.on(topics.telemetrie_zone(zone), on_telemetrie)
    bus.on(topics.demande(zone), on_demande, threaded=True)
    bus.on(topics.voisin_demande(zone), on_voisin_demande)
    bus.on(topics.voisin_reponse(zone), voisins.recevoir)
    bus.on(topics.verrou(zone), on_verrou)
    bus.start()
    log.info("zone %s démarrée (%d places, voisins %s)", zone, len(places), voisins.voisins)

    while True:
        bus.publish(topics.heartbeat(zone), {"zone": zone, "ts": time.time()})
        time.sleep(st["heartbeat_s"])


if __name__ == "__main__":
    main()
