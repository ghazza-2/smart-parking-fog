"""Nœud d'entrée : interface au portail + décision finale + verrouillage + affichage."""
import logging
import os
import time
import uuid
from collections import deque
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
from entree_app.etat import EtatParking
from entree_app.predictor import Predicteur

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("entree")

parking, st = charger_parking(), charger_settings()
bus = Bus("entree")
attente = Attente()
predicteur = Predicteur(os.getenv("MODEL_PATH"))
etat_parking = EtatParking(st["capteur_timeout_s"])
historique = deque(maxlen=30)  # vraies décisions prises, la plus récente en premier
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
    ok = bool(acks) and acks[0]["ok"]
    if ok:
        etat_parking.verrou_accorde(c["id"], st["verrou_ttl_s"], time.time())
    return ok


def afficher(message, **extra):
    dernier.update(message=message, ts=time.time(), **extra)
    bus.publish(topics.AFFICHAGE, {"message": message, **extra})


def chercher(req_id, cibles, zone_souhaitee, type_place):
    """Interroge les zones `cibles` et renvoie les candidats classés (score final)."""
    reponses = interroger(req_id, cibles, type_place)
    return classer([p for r in reponses for p in r["places"]], zone_souhaitee,
                   predicteur, st["poids"]["occ_prevue"], st["penalite_voisin"])


def _attribuer(zone_souhaitee, type_place):
    vivantes = zones_vivantes()
    if zone_souhaitee in vivantes:
        cibles = [zone_souhaitee]
    else:  # zone souhaitée en panne : on interroge directement ses voisins vivants
        cibles = [v for v in parking["zones"][zone_souhaitee]["voisins"] if v in vivantes]
    if not cibles:
        afficher("Service indisponible")
        raise HTTPException(503, "aucune zone disponible")

    # Si tous les verrous tentés échouent (autres conducteurs arrivés en même temps), on refait une
    # recherche à jour : les places déjà verrouillées ne sont plus proposées par les zones.
    for _ in range(st.get("tours_verrou", 3)):
        req_id = uuid.uuid4().hex[:8]
        candidats = chercher(req_id, cibles, zone_souhaitee, type_place)
        if not candidats and set(cibles) != set(vivantes):
            # la zone souhaitée et ses voisines sont pleines : on élargit à toutes les zones vivantes
            candidats = chercher(req_id, list(vivantes), zone_souhaitee, type_place)
        if not candidats:
            afficher("Parking complet")
            return {"statut": "complet", "req_id": req_id}

        for c in candidats[: st["essais_verrou"]]:
            if verrouiller(req_id, c):
                msg = f"Zone {c['zone']}, place {c['id']}"
                afficher(msg, zone=c["zone"], place=c["id"], type=type_place)
                return {"statut": "ok", "req_id": req_id, "zone": c["zone"], "place": c["id"],
                        "score_final": c["score_final"], "hors_zone_souhaitee": c["zone"] != zone_souhaitee,
                        "affichage": msg}
    afficher("Veuillez réessayer")
    return {"statut": "echec_verrou", "req_id": req_id}


def attribuer(zone_souhaitee, type_place):
    """Attribue une place et garde une trace de la décision réelle pour le tableau de bord."""
    trace = {"ts": time.time(), "zone_souhaitee": zone_souhaitee, "type": type_place}
    try:
        r = _attribuer(zone_souhaitee, type_place)
    except HTTPException:
        historique.appendleft({**trace, "statut": "indisponible"})
        raise
    historique.appendleft({**trace, "statut": r["statut"], "zone": r.get("zone"), "place": r.get("place"),
                           "score_final": r.get("score_final"), "hors_zone": r.get("hors_zone_souhaitee")})
    return r


@asynccontextmanager
async def lifespan(app):
    def on_heartbeat(t, m):
        vus[m["zone"]] = time.time()
        etat_parking.heartbeat(m["zone"], time.time())

    bus.on(topics.HEARTBEAT_ALL, on_heartbeat)
    bus.on(topics.GOSSIP_ALL, lambda t, m: etat_parking.gossip(m["zone"], m["libres"], m["total"], time.time()))
    bus.on(topics.REPONSE_ALL, lambda t, m: attente.recevoir(m["req_id"], m))
    bus.on(topics.VERROU_ACK_ALL, lambda t, m: attente.recevoir(f"{m['req_id']}:{m['place_id']}", m))
    bus.on(topics.TELEMETRIE_ALL,
           lambda t, m: etat_parking.telemetrie(t.rsplit("/", 1)[-1], m, time.time()))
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


class Depart(BaseModel):
    place: str


@app.post("/api/depart")
def depart(d: Depart):
    """Simule le départ du véhicule garé sur `place` (commande envoyée au simulateur de capteurs)."""
    if d.place not in parking["places"]:
        raise HTTPException(404, "place inconnue")
    bus.publish(topics.SIM_COMMANDE, {"cmd": "depart", "cible": d.place})
    return {"statut": "ok", "place": d.place}


@app.get("/api/dernier")
def get_dernier():
    return dernier


@app.get("/api/zones")
def get_zones():
    v = zones_vivantes()
    return {z: z in v for z in parking["zones"]}


@app.get("/api/parking")
def get_parking():
    """Plan statique : zones, voisinage, places (type, distances) et types de véhicule disponibles."""
    types = sorted({p["type"] for p in parking["places"].values()})
    return {"zones": parking["zones"], "places": parking["places"], "types": types}


@app.get("/api/etat")
def get_etat():
    """État réel : zones vivantes, état de chaque place (capteurs + verrous), dernières décisions."""
    now = time.time()
    return {"ts": now, "zones": get_zones(), "places": etat_parking.vue(parking["places"], now),
            "historique": list(historique), "message": dernier["message"],
            "evenements": list(etat_parking.journal),
            "echanges": {**etat_parking.echanges(parking["zones"], now),
                         "seuils": {"heartbeat_s": st["heartbeat_timeout_s"], "gossip_s": st["gossip_peremption_s"]}}}


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")
