"""Topics MQTT : contrat entre les nœuds. Toute modification passe par une PR relue par les 3 membres."""

AFFICHAGE = "parking/entree/affichage"
HEARTBEAT_ALL = "parking/+/heartbeat"
REPONSE_ALL = "parking/+/reponse"
VERROU_ACK_ALL = "parking/+/verrou/ack"
GOSSIP_ALL = "parking/+/gossip"
TELEMETRIE_ALL = "parking/+/telemetrie/+"   # lu par l'entrée pour le tableau de bord
SIM_COMMANDE = "parking/simulateur/commande"   # outil de test -> simulateurs


def telemetrie(zone, place):        # simulateur/capteur -> zone
    return f"parking/{zone}/telemetrie/{place}"


def telemetrie_zone(zone):          # abonnement d'une zone
    return f"parking/{zone}/telemetrie/+"


def demande(zone):                  # entrée -> zone souhaitée
    return f"parking/{zone}/demande"


def reponse(zone):                  # zone -> entrée
    return f"parking/{zone}/reponse"


def voisin_demande(zone):           # zone pleine -> zone voisine
    return f"parking/{zone}/voisin/demande"


def voisin_reponse(zone):           # voisin -> zone pleine (qui a posé la question)
    return f"parking/{zone}/voisin/reponse"


def verrou(zone):                   # entrée -> zone propriétaire de la place
    return f"parking/{zone}/verrou"


def verrou_ack(zone):               # zone -> entrée
    return f"parking/{zone}/verrou/ack"


def heartbeat(zone):
    return f"parking/{zone}/heartbeat"


def gossip(zone):                   # zone -> toutes les zones : places libres
    return f"parking/{zone}/gossip"
