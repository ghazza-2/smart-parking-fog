"""Simulateur de capteurs : publie l'état des places en MQTT (retenu + keepalive périodique).
MODE=synthetic (défaut) : bascule aléatoire de places.
MODE=csv : rejoue le CSV Kaggle (colonnes à régler dans config/settings.yaml, section csv)."""
import csv
import itertools
import logging
import os
import random
import time
import zlib

from common import topics
from common.config import charger_parking, charger_settings
from common.mqtt_client import Bus

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("simulateur")


def evenements_synthetiques(ids):
    while True:
        yield random.choice(ids), random.choice(["libre", "occupe"])


def evenements_csv(ids, cfg):
    with open(cfg["fichier"], newline="", encoding="utf-8") as f:
        lignes = list(csv.DictReader(f))
    log.info("CSV chargé : %d lignes", len(lignes))
    for ligne in itertools.cycle(lignes):
        # Les identifiants du CSV sont rattachés de façon stable aux places de la config.
        pid = ids[zlib.crc32(str(ligne[cfg["col_place"]]).encode()) % len(ids)]
        yield pid, "occupe" if ligne[cfg["col_statut"]] in cfg["valeurs_occupe"] else "libre"


def main():
    zones = [z for z in os.getenv("ZONES", "A,B,C").split(",") if z]
    intervalle = float(os.getenv("INTERVALLE_S", "1.0"))
    keepalive = float(os.getenv("KEEPALIVE_S", "10"))
    parking, st = charger_parking(), charger_settings()
    ids = sorted(pid for pid, p in parking["places"].items() if p["zone"] in zones)
    etat = {pid: random.choice(["libre", "occupe"]) for pid in ids}

    bus = Bus("simulateur-" + "-".join(zones))
    bus.start()

    def pub(pid):
        bus.publish(topics.telemetrie(parking["places"][pid]["zone"], pid),
                    {"etat": etat[pid], "ts": time.time()}, retain=True)

    for pid in ids:
        pub(pid)
    source = (evenements_csv(ids, st["csv"]) if os.getenv("MODE") == "csv"
              else evenements_synthetiques(ids))
    dernier = time.time()
    for pid, e in source:
        etat[pid] = e
        pub(pid)
        if time.time() - dernier > keepalive:  # un capteur réel émet périodiquement
            for p in ids:
                pub(p)
            dernier = time.time()
        time.sleep(intervalle)


if __name__ == "__main__":
    main()
