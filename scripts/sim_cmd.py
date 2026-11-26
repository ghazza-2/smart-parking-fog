"""Envoie une commande de test aux simulateurs.

  uv run python scripts/sim_cmd.py saturer A     # zone A pleine (capteurs figés à « occupe »)
  uv run python scripts/sim_cmd.py liberer A     # la zone A retrouve son état de départ
  uv run python scripts/sim_cmd.py depart A03    # le véhicule garé en A03 quitte sa place
  uv run python scripts/sim_cmd.py muet A03      # capteur muet (ou toute une zone : muet B)
  uv run python scripts/sim_cmd.py parler A03    # le capteur reparle
  uv run python scripts/sim_cmd.py auto          # retour à l'état de départ
Broker : MQTT_HOST (défaut localhost), MQTT_PORT (défaut 1883).
"""
import argparse
import json
import os

import paho.mqtt.publish as publish

CHAMPS = {"saturer": "zone", "liberer": "zone", "muet": "cible", "parler": "cible", "depart": "cible"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=[*CHAMPS, "auto"])
    ap.add_argument("arg", nargs="?")
    a = ap.parse_args()
    msg = {"cmd": a.cmd}
    if a.cmd in CHAMPS:
        if a.arg is None:
            ap.error(f"« {a.cmd} » demande un argument ({CHAMPS[a.cmd]})")
        msg[CHAMPS[a.cmd]] = a.arg
    publish.single("parking/simulateur/commande", json.dumps(msg), qos=1,
                   hostname=os.getenv("MQTT_HOST", "localhost"), port=int(os.getenv("MQTT_PORT", 1883)))
    print("envoyé :", msg)


if __name__ == "__main__":
    main()
