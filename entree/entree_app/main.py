"""Nœud d'entrée : interface au portail + décision finale + verrouillage + affichage."""
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from common import topics
from common.attente import Attente
from common.config import charger_parking, charger_settings
from common.mqtt_client import Bus
from entree_app.decision import classer
from entree_app.predictor import Predicteur

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("entree")

parking, st = charger_parking(), charger_settings()
bus = Bus("entree")
attente = Attente()
predicteur = Predicteur(os.getenv("MODEL_PATH"))
vus = {}  # zone -> instant de réception du dernier heartbeat (horloge locale)
dernier = {"message": "En attente d'un véhicule", "ts": None}
WEB = Path(__file__).resolve().parent.parent / "web"


def zones_vivantes():
    now = time.time()
    return {z for z in parking["zones"] if now - vus.get(z, 0) < st["heartbeat_timeout_s"]}


def interroger(req_id, cibles, type_place):
    attente.ouvrir(req_id, len(cibles))
    for z in cibles:
        bus.publish(topics.demande(z), {"req_id": req_id, "type": type_place})
    return attente.attendre(req_id, st["timeouts"]["reponse_zone_s"])


def verrouiller(req_id, c):
    cle = f"{req_id}:{c['id']}"
    attente.ouvrir(cle, 1)
    bus.publish(topics.verrou(c["zone"]),
                {"req_id": req_id, "place_id": c["id"], "ttl": st["verrou_ttl_s"]})
    acks = attente.attendre(cle, st["timeouts"]["verrou_s"])
    return bool(acks) and acks[0]["ok"]


def afficher(message, **extra):
    dernier.update(message=message, ts=time.time(), **extra)
    bus.publish(topics.AFFICHAGE, {"message": message, **extra})


def attribuer(zone_souhaitee, type_place):
    vivantes = zones_vivantes()
    if zone_souhaitee in vivantes:
        cibles = [zone_souhaitee]
    else:  # zone souhaitée en panne : on interroge directement ses voisins vivants
        cibles = [v for v in parking["zones"][zone_souhaitee]["voisins"] if v in vivantes]
    if not cibles:
        afficher("Service indisponible")
        raise HTTPException(503, "aucune zone disponible")

    req_id = uuid.uuid4().hex[:8]
    reponses = interroger(req_id, cibles, type_place)
    candidats = classer([p for r in reponses for p in r["places"]], zone_souhaitee,
                        predicteur, st["poids"]["occ_prevue"], st["penalite_voisin"])
    if not candidats:
        afficher("Parking complet")
        return {"statut": "complet", "req_id": req_id}

    for c in candidats[: st["essais_verrou"]]:
        if verrouiller(req_id, c):
            msg = f"Zone {c['zone']}, place {c['id']}"
            afficher(msg, zone=c["zone"], place=c["id"])
            return {"statut": "ok", "req_id": req_id, "zone": c["zone"], "place": c["id"],
                    "score_final": c["score_final"], "hors_zone_souhaitee": c["zone"] != zone_souhaitee,
                    "affichage": msg}
    afficher("Veuillez réessayer")
    return {"statut": "echec_verrou", "req_id": req_id}


@asynccontextmanager
async def lifespan(app):
    bus.on(topics.HEARTBEAT_ALL, lambda t, m: vus.__setitem__(m["zone"], time.time()))
    bus.on(topics.REPONSE_ALL, lambda t, m: attente.recevoir(m["req_id"], m))
    bus.on(topics.VERROU_ACK_ALL, lambda t, m: attente.recevoir(f"{m['req_id']}:{m['place_id']}", m))
    bus.start()
    yield


app = FastAPI(title="Nœud d'entrée", lifespan=lifespan)


class Demande(BaseModel):
    zone: str
    type: str = "standard"


@app.post("/api/demande")
def demande(d: Demande):
    if d.zone not in parking["zones"]:
        raise HTTPException(404, "zone inconnue")
    return attribuer(d.zone, d.type)


@app.get("/api/dernier")
def get_dernier():
    return dernier


@app.get("/api/zones")
def get_zones():
    v = zones_vivantes()
    return {z: z in v for z in parking["zones"]}


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")
