"""Nœud d'entrée : une seule interface (vue d'ensemble) à l'entrée du parking. Voir passerelle.py.

Variables : NOEUDS (« A=http://pc1:8100,B=http://pc2:8100,C=http://pc3:8100 » : adresse de chaque nœud de zone).
"""
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from common import httpjson
from common.config import charger_parking, charger_settings
from entree_app.passerelle import Passerelle

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("entree")

WEB = Path(__file__).resolve().parent.parent / "web"
PERIODE_S = 1.0


class Demande(BaseModel):
    zone: str
    type: str = "standard"


class Depart(BaseModel):
    place: str


def construire_app(passerelle, periode_s=PERIODE_S):
    parking = passerelle.parking

    @asynccontextmanager
    async def lifespan(app):
        def boucle():
            while True:
                try:
                    passerelle.rafraichir()
                except Exception:
                    log.exception("échec de la collecte de l'état des nœuds")
                time.sleep(periode_s)

        threading.Thread(target=boucle, daemon=True).start()
        log.info("entrée démarrée : nœuds %s", passerelle.urls)
        yield

    app = FastAPI(title="Nœud d'entrée (affichage)", lifespan=lifespan)

    @app.post("/api/demande")
    def demande(d: Demande):
        if d.zone not in parking["zones"]:
            raise HTTPException(404, "zone inconnue")
        rep, erreur = passerelle.demande(d.zone, d.type)
        if rep is None:
            raise HTTPException(503, erreur)
        return rep

    @app.post("/api/depart")
    def depart(d: Depart):
        if d.place not in parking["places"]:
            raise HTTPException(404, "place inconnue")
        if not passerelle.depart(d.place):
            raise HTTPException(503, "nœud de la zone injoignable")
        return {"statut": "ok", "place": d.place}

    @app.get("/api/dernier")
    def dernier():
        return passerelle.dernier

    @app.get("/api/zones")
    def zones():
        return passerelle.zones_en_ligne()

    @app.get("/api/parking")
    def get_parking():
        """Plan statique : zones, voisinage, places (type, distances) et types de véhicule disponibles."""
        types = sorted({p["type"] for p in parking["places"].values()})
        return {"zones": parking["zones"], "places": parking["places"], "types": types}

    @app.get("/api/etat")
    def etat():
        return passerelle.vue()

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    return app


if os.getenv("NOEUDS"):   # lancé par uvicorn : entree_app.main:app
    app = construire_app(Passerelle(charger_parking(), httpjson.lire_urls(os.getenv("NOEUDS")),
                                    charger_settings(), httpjson))
