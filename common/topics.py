"""Topics MQTT : uniquement le bus LOCAL d'un nœud (capteurs <-> nœud <-> son simulateur).

Chaque PC a son propre broker Mosquitto. Aucun message MQTT ne circule entre PC :
les échanges entre nœuds voisins passent en HTTP direct (voir docs/messages.md).
"""

SIM_COMMANDE = "parking/simulateur/commande"   # outil de test -> simulateur local


def telemetrie(zone, place):        # capteur/simulateur -> nœud de la zone
    return f"parking/{zone}/telemetrie/{place}"


def telemetrie_zone(zone):          # abonnement du nœud
    return f"parking/{zone}/telemetrie/+"


def attribution(zone):              # nœud -> simulateur local : une place vient d'être réservée
    return f"parking/{zone}/attribution"
