"""Scénarios de test qui mettent le fog en valeur, exécutés sur le système EN MARCHE (make up).

  uv run python scripts/scenarios.py                  # tous les scénarios (~4 min)
  uv run python scripts/scenarios.py --only 2,3       # certains scénarios
  uv run python scripts/scenarios.py --stop "docker compose stop zone-b" --start "docker compose start zone-b"

0 Aucun changement sans demande        1 Latence de décision locale          4 Capteurs muets (données douteuses écartées)
2 Concurrence : zéro double attribution   5 Panne d'un nœud de zone (détection + continuité + reprise)
3 Zone saturée : débordement vers les voisines   6 Bilan : messages traités localement
Chaque scénario affiche des mesures et des vérifications ; code de sortie 1 si une vérification échoue.
"""
import argparse
import json
import os
import statistics
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections import Counter

import paho.mqtt.publish as publish
import yaml

API = os.getenv("API", "http://localhost:8000")
ECHECS = []


def http(chemin, corps=None):
    req = urllib.request.Request(API + chemin, data=None if corps is None else json.dumps(corps).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:  # 503 : aucune zone disponible
        return {"statut": "indisponible", "code": e.code}


def demande(zone, type_="standard"):
    t0 = time.perf_counter()
    r = http("/api/demande", {"zone": zone, "type": type_})
    r["ms"] = (time.perf_counter() - t0) * 1000
    return r


CHAMPS = {"saturer": "zone", "liberer": "zone", "muet": "cible", "parler": "cible", "depart": "cible"}


def sim(cmd, arg=None):
    msg = {"cmd": cmd, **({CHAMPS[cmd]: arg} if arg is not None else {})}
    publish.single("parking/simulateur/commande", json.dumps(msg), qos=1,
                   hostname=os.getenv("MQTT_HOST", "localhost"), port=int(os.getenv("MQTT_PORT", 1883)))


def attendre(cond, timeout, pas=0.4):
    """Secondes écoulées jusqu'à ce que cond() soit vraie, ou None si le délai est dépassé."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return time.time() - t0
        time.sleep(pas)
    return None


def libres_standard(plan, zone=None, hors=None):
    e = http("/api/etat")["places"]
    return sum(1 for i, p in plan["places"].items() if p["type"] == "standard" and (zone is None or p["zone"] == zone)
               and p["zone"] != hors
               and e[i]["etat"] == "libre" and not e[i]["reservee"])


def preparer(plan, cfg, n, hors=None):
    """Remet le parking à son état de départ (après l'arrivée des conducteurs en route) et attend n places libres."""
    time.sleep(cfg["simulation"]["delai_arrivee_guidee_s"] + 2)
    sim("auto")
    if attendre(lambda: libres_standard(plan, None, hors) >= n, 30) is None:
        print(f"   (attention : moins de {n} places libres, résultats moins fiables)")


def ok(nom, cond, detail=""):
    print(f"   {'✅' if cond else '❌'} {nom}" + (f" : {detail}" if detail else ""))
    if not cond:
        ECHECS.append(nom)


def titre(n, texte):
    print(f"\n=== Scénario {n} : {texte}")


def s0_stabilite(plan, cfg, a):
    titre(0, "aucun changement d'état sans demande (rien n'est aléatoire)")
    sim("auto")
    time.sleep(3)
    avant, n0 = http("/api/etat"), len(http("/api/etat")["evenements"])
    time.sleep(a.stabilite_s)
    apres = http("/api/etat")
    ok(f"états identiques après {a.stabilite_s} s sans demande",
       {i: v["etat"] for i, v in avant["places"].items()} == {i: v["etat"] for i, v in apres["places"].items()})
    ok("aucun nouvel événement dans le journal", len(apres["evenements"]) == n0)
    occ = [i for i, v in apres["places"].items() if v["etat"] == "occupe"]
    print(f"   places occupées au départ (settings.yaml) : {sorted(occ)}")
    r = demande("A")
    time.sleep(cfg["simulation"]["delai_arrivee_guidee_s"] + 3)
    e = http("/api/etat")
    ok("après une demande : la place est occupée par le conducteur guidé",
       r["statut"] == "ok" and e["places"][r["place"]]["etat"] == "occupe", str(r.get("affichage")))
    ok("et le journal explique pourquoi", e["evenements"] and e["evenements"][0]["cause"] == "arrivee_guidee",
       e["evenements"][0]["texte"] if e["evenements"] else "")
    sim("depart", r["place"])
    time.sleep(2)
    ok("départ simulé : la place redevient libre", http("/api/etat")["places"][r["place"]]["etat"] == "libre")


def s1_latence(plan, cfg, a):
    titre(1, "latence de décision (tout se passe dans le parking)")
    preparer(plan, cfg, 6)
    ms = [demande(z)["ms"] for z in "ABCABC"]
    p50, mx = statistics.median(ms), max(ms)
    print(f"   6 demandes : médiane {p50:.0f} ms, max {mx:.0f} ms")
    ok("décision en moins de 500 ms", mx < 500, f"max {mx:.0f} ms")
    print(f"   estimation d'une architecture cloud (RTT {a.rtt_cloud_ms} ms, aller-retour capteur→cloud→écran) : "
          f"~{p50 + 2 * a.rtt_cloud_ms:.0f} ms (estimation, non mesurée)")


def s2_concurrence(plan, cfg, a):
    titre(2, "concurrence : 6 conducteurs arrivent exactement en même temps")
    preparer(plan, cfg, 6)
    res, barriere = [], threading.Barrier(6)

    def go(z):
        barriere.wait()
        res.append(demande(z))

    th = [threading.Thread(target=go, args=("A",)) for _ in range(6)]
    [t.start() for t in th]
    [t.join() for t in th]
    places = [r["place"] for r in res if r["statut"] == "ok"]
    print(f"   statuts : {dict(Counter(r['statut'] for r in res))} ; places : {sorted(places)}")
    ok("aucune place attribuée deux fois (verrou)", len(places) == len(set(places)),
       f"{len(places)} attributions, {len(set(places))} places distinctes")
    ok("les 6 conducteurs sont servis (verrou + nouvelle recherche en cas de collision)",
       len(places) == 6, f"{len(places)}/6 servis")


def s3_saturation(plan, cfg, a):
    titre(3, "zone A saturée : les conducteurs sont redirigés vers les voisines")
    preparer(plan, cfg, 3, hors="A")
    sim("saturer", "A")
    attendre(lambda: all(http("/api/etat")["places"][i]["etat"] == "occupe" for i, p in plan["places"].items()
                         if p["zone"] == "A"), 15)
    time.sleep(cfg["gossip_s"] + 1)  # laisse le gossip annoncer « A : 0 libre »
    res = [demande("A") for _ in range(3)]
    zones = Counter(r.get("zone") for r in res if r["statut"] == "ok")
    print(f"   3 demandes pour la zone A -> placées en {dict(zones)} ; messages d'affichage : "
          f"{[r.get('affichage') for r in res]}")
    ok("aucun conducteur refusé alors que A est pleine", all(r["statut"] == "ok" for r in res),
       str([r["statut"] for r in res]))
    ok("tous redirigés hors de A", all(r.get("hors_zone_souhaitee") for r in res if r["statut"] == "ok"))
    sim("liberer", "A")


def s4_muets(plan, cfg, a):
    titre(4, "capteurs de la zone B muets : leurs données ne sont plus crues")
    preparer(plan, cfg, 3, hors="B")
    sim("muet", "B")
    idsB = [i for i, p in plan["places"].items() if p["zone"] == "B"]
    t = attendre(lambda: all(http("/api/etat")["places"][i]["etat"] == "inconnu" for i in idsB),
                 cfg["capteur_timeout_s"] + 10)
    ok("places de B passées « inconnu » après le délai capteur", t is not None,
       f"détecté après {t:.0f} s (seuil {cfg['capteur_timeout_s']} s)" if t else "")
    res = [demande("B", "standard") for _ in range(2)]
    ok("aucune place de B proposée (muette = occupée par prudence)",
       all(r.get("zone") != "B" for r in res if r["statut"] == "ok"), str([r.get("affichage") for r in res]))
    sim("parler", "B")
    t = attendre(lambda: all(http("/api/etat")["places"][i]["etat"] != "inconnu" for i in idsB), 15)
    ok("capteurs rétablis, zone B de nouveau lue", t is not None, f"{t:.1f} s" if t else "")


def s5_panne(plan, cfg, a):
    titre(5, "panne du nœud de zone B (processus arrêté)")
    preparer(plan, cfg, 3, hors="B")
    subprocess.run(a.stop, shell=True, check=False, capture_output=True)
    t = attendre(lambda: http("/api/etat")["zones"]["B"] is False, 30)
    ok("panne détectée par heartbeat", t is not None,
       f"en {t:.1f} s (seuil {cfg['heartbeat_timeout_s']} s)" if t else "non détectée")
    res = [demande("B") for _ in range(3)]
    ok("aucun conducteur refusé pendant la panne", all(r["statut"] == "ok" for r in res),
       str([r.get("affichage") for r in res]))
    ok("conducteurs redirigés vers A ou C", all(r.get("zone") in ("A", "C") for r in res if r["statut"] == "ok"))
    subprocess.run(a.start, shell=True, check=False, capture_output=True)
    t = attendre(lambda: http("/api/etat")["zones"]["B"] is True, 40)
    ok("zone B réintégrée après redémarrage", t is not None, f"en {t:.1f} s" if t else "")


def s6_bilan(plan, cfg, a):
    titre(6, "bilan : ce qui est resté dans le parking")
    c = http("/api/etat")["echanges"]
    print(f"   Messages vus par l'entrée en {c['depuis_s']} s : télémétrie {c['compteurs'].get('telemetrie', 0)}, "
          f"gossip {c['compteurs'].get('gossip', 0)}, heartbeat {c['compteurs'].get('heartbeat', 0)}")
    print("   Tous ces messages restent sur le réseau local du parking ; aucun cloud n'est sollicité pour décider.")
    print("   Une architecture centralisée enverrait la télémétrie brute à distance et dépendrait de la connexion.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="0,1,2,3,4,5,6")
    ap.add_argument("--stabilite-s", type=int, default=25)
    ap.add_argument("--stop", default="docker compose stop zone-b")
    ap.add_argument("--start", default="docker compose start zone-b")
    ap.add_argument("--rtt-cloud-ms", type=int, default=80)
    a = ap.parse_args()
    d = os.getenv("CONFIG_DIR", "config")
    cfg = yaml.safe_load(open(os.path.join(d, "settings.yaml"), encoding="utf-8"))
    plan = http("/api/parking")
    for n, f in enumerate([s0_stabilite, s1_latence, s2_concurrence, s3_saturation, s4_muets, s5_panne, s6_bilan], 0):
        if str(n) in a.only.split(","):
            f(plan, cfg, a)
    sim("auto")
    print("\n" + ("Tous les contrôles sont passés." if not ECHECS else f"Contrôles en échec : {ECHECS}"))
    raise SystemExit(1 if ECHECS else 0)


if __name__ == "__main__":
    main()
