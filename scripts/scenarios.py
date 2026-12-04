"""Scénarios de test qui mettent le fog en valeur, exécutés sur le système EN MARCHE (make up).

  uv run python scripts/scenarios.py                  # tous les scénarios (~5 min)
  uv run python scripts/scenarios.py --only 2,3       # certains scénarios
  uv run python scripts/scenarios.py --stop "docker compose stop zone-b" --start "docker compose start zone-b"

0 Aucun changement sans demande        1 Latence de décision locale          4 Capteurs muets (données douteuses écartées)
2 Concurrence : zéro double attribution   5 Panne d'un nœud de zone (détection + continuité + reprise)
3 Zone saturée : débordement vers les voisins   6 Bilan : messages échangés entre nœuds
7 Cascade pair-à-pair : A pleine, B pleine -> la place vient de C, relayée par B
8 Indépendance : l'entrée est arrêtée, les nœuds continuent de décider seuls
9 Le client choisit la zone B, mais B est PLEINE : B interroge ses voisins directs A et C
10 Le client choisit la zone B, mais B est HORS SERVICE : l'entrée bascule sur un voisin direct (A)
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

import yaml

import brokers

API = os.getenv("API", "http://localhost:8000")                  # interface d'entrée (affichage)
NOEUD_A = os.getenv("NOEUD_A", "http://localhost:8101")          # API directe du nœud A
ECHECS = []


def http(chemin, corps=None, base=None):
    req = urllib.request.Request((base or API) + chemin, data=None if corps is None else json.dumps(corps).encode(),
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
    brokers.envoyer(msg, arg)   # chaque nœud a son broker local : la commande va au nœud concerné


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
    time.sleep(cfg["heartbeat_s"] + 1)  # laisse le gossip annoncer « A : 0 libre »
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
    k = c["compteurs"]
    print(f"   Depuis {c['depuis_s']} s, cumul sur les nœuds : télémétrie capteurs {k.get('telemetrie', 0)} "
          f"(restent dans le nœud), gossip entre voisins {k.get('gossip_recu', 0)}, "
          f"recherches relayées {k.get('recherche_recue', 0)}, verrous relayés {k.get('verrou_recu', 0)}")
    print("   La télémétrie reste locale ; seuls de petits messages circulent entre voisins directs, "
          "et aucun cloud ni nœud central n'est sollicité pour décider.")


def s7_cascade(plan, cfg, a):
    titre(7, "cascade pair-à-pair : A pleine et B pleine, la place vient de C via B")
    preparer(plan, cfg, 3, hors="A")
    sim("saturer", "A")
    sim("saturer", "B")
    attendre(lambda: all(http("/api/etat")["places"][i]["etat"] == "occupe" for i, p in plan["places"].items()
                         if p["zone"] in "AB"), 15)
    time.sleep(cfg["heartbeat_s"] + 1)
    r = demande("A")
    print(f"   demande pour A -> {r.get('affichage')} ; chemin suivi : {r.get('chemin')}")
    ok("la place est attribuée dans la zone C", r["statut"] == "ok" and r.get("zone") == "C")
    ok("la recherche est passée de voisin en voisin : A -> B -> C", r.get("chemin") == ["B", "C"])
    sim("liberer", "A")
    sim("liberer", "B")


def s8_independance(plan, cfg, a):
    titre(8, "indépendance : sans l'interface d'entrée, les nœuds décident encore seuls")
    preparer(plan, cfg, 3)
    subprocess.run(a.stop_entree, shell=True, check=False, capture_output=True)
    time.sleep(2)
    r = http("/api/demande", {"type": "standard"}, base=NOEUD_A)
    ok("le nœud A attribue une place sans passer par l'entrée", r.get("statut") == "ok", str(r.get("affichage")))
    subprocess.run(a.start_entree, shell=True, check=False, capture_output=True)

    def entree_revenue():
        try:
            return http("/api/etat")["zones"]["A"] is True
        except (urllib.error.URLError, OSError, KeyError):
            return False   # l'entrée redémarre

    ok("l'entrée revient et retrouve la vue d'ensemble", attendre(entree_revenue, 40) is not None)


def etat_frais():
    """Vue de l'entrée après son prochain rafraîchissement (elle interroge les nœuds chaque seconde)."""
    time.sleep(1.6)
    return http("/api/etat")


def recherches_recues():
    return etat_frais()["echanges"]["compteurs"].get("recherche_recue", 0)


def s9_zone_pleine(plan, cfg, a):
    titre(9, "le client choisit la zone B mais B est pleine : B interroge ses voisins directs A et C")
    preparer(plan, cfg, 4, hors="B")
    sim("saturer", "B")
    attendre(lambda: libres_standard(plan, "B") == 0, 20)
    time.sleep(cfg["heartbeat_s"] + 1)               # les voisins apprennent que B est pleine (gossip)
    avant = recherches_recues()
    r = demande("B")
    apres = etat_frais()
    h = apres["historique"][0]
    print(f"   demande pour B -> {r.get('affichage')} ; décidé par le nœud {h.get('noeud')}, chemin {r.get('chemin')}")
    ok("la demande est traitée par le nœud B lui-même (zone choisie, en ligne)", h.get("noeud") == "B")
    ok("B ne peut pas répondre seule : une place est proposée par un voisin", r["statut"] == "ok" and r["zone"] in ("A", "C"))
    ok("le chemin est direct : B ➜ voisin", r.get("chemin") == [r["zone"]] and r.get("via_voisins") is True)
    n = apres["echanges"]["compteurs"].get("recherche_recue", 0) - avant
    ok("B a interrogé ses DEUX voisins directs (A et C)", n == 2, f"{n} recherches reçues")
    sim("liberer", "B")


def s10_zone_hors_service(plan, cfg, a):
    titre(10, "le client choisit la zone B mais B est hors service : l'entrée bascule sur un voisin direct")
    preparer(plan, cfg, 3, hors="B")
    subprocess.run(a.stop, shell=True, check=False, capture_output=True)
    t = attendre(lambda: http("/api/etat")["zones"]["B"] is False, 30)
    ok("l'entrée constate que le nœud B est hors ligne", t is not None, f"en {t:.1f} s" if t else "")
    r = demande("B")
    h = etat_frais()["historique"][0]
    print(f"   demande pour B -> {r.get('affichage')} ; décidé par le nœud {h.get('noeud')}")
    ok("la demande est reprise par un voisin direct de B (nœud A)", h.get("noeud") == "A" and h.get("zone_souhaitee") == "B")
    ok("le conducteur reçoit quand même une place", r["statut"] == "ok")
    ok("la place est en A (C n'est joignable que par B, hors service)", r.get("zone") == "A")
    subprocess.run(a.start, shell=True, check=False, capture_output=True)
    t = attendre(lambda: http("/api/etat")["zones"]["B"] is True, 40)
    ok("le nœud B est réintégré après redémarrage", t is not None, f"en {t:.1f} s" if t else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="0,1,2,3,4,5,6,7,8,9,10")
    ap.add_argument("--stabilite-s", type=int, default=25)
    ap.add_argument("--stop", default="docker compose stop zone-b")
    ap.add_argument("--start", default="docker compose start zone-b")
    ap.add_argument("--stop-entree", default="docker compose stop entree")
    ap.add_argument("--start-entree", default="docker compose start entree")
    ap.add_argument("--rtt-cloud-ms", type=int, default=80)
    a = ap.parse_args()
    d = os.getenv("CONFIG_DIR", "config")
    cfg = yaml.safe_load(open(os.path.join(d, "settings.yaml"), encoding="utf-8"))
    plan = http("/api/parking")
    for n, f in enumerate([s0_stabilite, s1_latence, s2_concurrence, s3_saturation, s4_muets, s5_panne, s6_bilan, s7_cascade, s8_independance, s9_zone_pleine, s10_zone_hors_service], 0):
        if str(n) in a.only.split(","):
            f(plan, cfg, a)
    sim("auto")
    print("\n" + ("Tous les contrôles sont passés." if not ECHECS else f"Contrôles en échec : {ECHECS}"))
    raise SystemExit(1 if ECHECS else 0)


if __name__ == "__main__":
    main()
