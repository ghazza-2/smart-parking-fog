"""Chargement de la configuration partagée (parking.json + settings.yaml)."""
import json
import os

import yaml

CONFIG_DIR = os.getenv("CONFIG_DIR", "/config")


def charger_parking():
    with open(os.path.join(CONFIG_DIR, "parking.json"), encoding="utf-8") as f:
        return json.load(f)


def charger_settings():
    with open(os.path.join(CONFIG_DIR, "settings.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def bornes(places):
    """Min/max globaux des distances, pour normaliser entre 0 (meilleur) et 1 (pire)."""
    return {k: (min(p[k] for p in places.values()), max(p[k] for p in places.values()))
            for k in ("d_entree", "d_sortie")}
