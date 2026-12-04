"""Nœud fog d'une zone (un par PC) : API HTTP + capteurs MQTT locaux + échanges avec les voisins directs.

Variables : ZONE_ID, VOISINS_URLS ("B=http://pc2:8100,C=..." : adresses des SEULS voisins directs),
MQTT_HOST (broker LOCAL de ce PC), MODEL_PATH (modèle d'occupation prévue, facultatif).
"""
import logging
import os
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from common import topics
from common.config import charger_parking, charger_settings
from common.httpjson import lire_urls
from common.mqtt_client import Bus
from common.predictor import Predicteur
from zone_app.noeud import Noeud
from zone_app.transport import HttpTransport

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("zone")


def creer_noeud(zone, bus=None, urls=None):
    parking, st = charger_parking(), charger_settings()
    if zone not in parking["zones"]:
        raise SystemExit(f"zone inconnue : {zone!r}")
    urls = lire_urls(os.getenv("VOISINS_URLS")) if urls is None else urls
    for v in parking["zones"][zone]["voisins"]:
        if v not in urls:
            log.warning("voisin %s sans adresse dans VOISINS_URLS : il sera ignoré", v)
    attribuer_sim = (lambda pid, typ: bus.publish(topics.attribution(zone), {"place": pid, "type": typ})) if bus else None
    return Noeud(zone, parking, st, Predicteur(os.getenv("MODEL_PATH")), HttpTransport(urls), attribuer_sim)


class Demande(BaseModel):
    type: str = "standard"
    zone_souhaitee: str | None = None   # renseignée par l'entrée quand elle bascule vers un voisin


class Depart(BaseModel):
    place: str


class Gossip(BaseModel):
    de: str
    libres: int
    total: int


class Recherche(BaseModel):
    req_id: str
    de: str
    type: str = "standard"
    visites: list[str] = []
    budget_s: float = 0.0
    ttl: int = 0


class Verrou(BaseModel):
    req_id: str
    de: str
    place_id: str
    ttl: float
    type: str = "standard"
    chemin: list[str] = []


def construire_app(noeud, bus=None):
    """API HTTP d'un nœud. `bus` : broker MQTT LOCAL (capteurs) ; None dans les tests."""

    @asynccontextmanager
    async def lifespan(app):
        def boucle_gossip():
            while True:
                try:
                    noeud.envoyer_gossip()
                except Exception:
                    log.exception("échec de l'envoi du gossip")
                time.sleep(noeud.st["heartbeat_s"])

        if bus:
            bus.on(topics.telemetrie_zone(noeud.zone),
                   lambda t, m: noeud.maj_telemetrie(t.rsplit("/", 1)[-1], m))
            threading.Thread(target=bus.start, daemon=True).start()   # le broker local peut démarrer après nous
        threading.Thread(target=boucle_gossip, daemon=True).start()
        log.info("nœud %s démarré (%d places, voisins directs %s)", noeud.zone, len(noeud.places),
                 noeud.voisins.voisins)
        yield

    app = FastAPI(title=f"Nœud fog zone {noeud.zone}", lifespan=lifespan)

    # --- API client (appelée par l'interface d'entrée, ou directement) -----------------------------------------------
    @app.post("/api/demande")
    def demande(d: Demande):
        return noeud.attribuer(d.type, d.zone_souhaitee)

    @app.post("/api/depart")
    def depart(d: Depart):
        """Simule le départ du véhicule garé sur `place` (commande pour le simulateur de capteurs LOCAL)."""
        if d.place not in noeud.places:
            raise HTTPException(404, "place inconnue dans cette zone")
        if bus is None:
            raise HTTPException(503, "pas de bus MQTT local")
        bus.publish(topics.SIM_COMMANDE, {"cmd": "depart", "cible": d.place})
        return {"statut": "ok", "place": d.place}

    @app.get("/api/etat")
    def etat():
        return noeud.etat()


    # --- API pair-à-pair (appelée uniquement par les voisins directs) --------------------------------------------
    @app.post("/pair/gossip")
    def pair_gossip(m: Gossip):
        return noeud.recevoir_gossip(m.model_dump())

    @app.post("/pair/recherche")
    def pair_recherche(m: Recherche):
        return noeud.traiter_recherche(m.model_dump())

    @app.post("/pair/verrou")
    def pair_verrou(m: Verrou):
        return noeud.traiter_verrou(m.model_dump())

    return app


ZONE = os.getenv("ZONE_ID", "")
if ZONE:   # lancé par uvicorn : zone_app.main:app
    _bus = Bus(f"zone-{ZONE}")
    app = construire_app(creer_noeud(ZONE, _bus), _bus)
