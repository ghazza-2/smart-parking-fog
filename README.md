# Smart Parking décentralisé en Fog Computing

**Un PC = un nœud fog autonome** (zone A, B, C). Chaque nœud décide seul pour ses clients et ne communique
qu'avec ses **voisins directs** (pair-à-pair, HTTP). Le **nœud d'entrée** n'est qu'une interface d'affichage :
une seule vue d'ensemble à l'entrée du parking, sans aucune décision.

```
            ┌────────────────────────────┐
            │  Interface d'entrée        │  affichage + relais de la demande du conducteur
            └──┬───────────┬──────────┬──┘  (peut tomber : les nœuds continuent seuls)
               ┆           ┆          ┆
          ┌────▼───┐   ┌───▼────┐  ┌──▼─────┐
          │ Nœud A │◄─►│ Nœud B │◄►│ Nœud C │     pair-à-pair : HTTP direct entre voisins
          └───┬────┘   └───┬────┘  └───┬────┘
         broker MQTT   broker MQTT  broker MQTT    chaque PC a SON broker local
         + capteurs    + capteurs   + capteurs
```

## Comment une demande est traitée
1. Le conducteur choisit un type de véhicule et une zone ; l'entrée transmet la demande au nœud de cette zone
   (ou à un de ses voisins directs si ce nœud est hors ligne).
2. Le nœud, s'il a des places adaptées, **décide seul** : score, modèle prédictif, verrou. Aucun message réseau.
3. Sinon il interroge ses **voisins directs**. Si un voisin ne peut pas répondre non plus, **il interroge à son
   tour ses propres voisins** : A → B → C (jamais de retour vers un nœud déjà visité, profondeur limitée par
   `max_sauts`).
4. Les candidats remontent le chemin inverse ; le nœud d'origine choisit la meilleure place et le verrou est
   **relayé de voisin en voisin** jusqu'au nœud propriétaire de la place.
5. Heartbeat et gossip (nombre de places libres) sont échangés uniquement entre voisins directs ; un voisin
   muet n'est plus interrogé.

Détail des messages : `docs/messages.md`.

L'interface d'entrée affiche en direct les échanges entre nœuds, comme une capture réseau : source ➜ destination,
type (recherche, verrou, gossip, demande), contenu, numéro de recherche et durée, avec les liens du schéma qui
s'illuminent. Si B est pleine, on y voit B interroger A **et** C.

## Démarrage rapide (une machine)
```bash
cp .env.example .env         # rien à modifier pour un test local
make up                      # docker compose --profile all up --build -d
# interface d'entrée : http://localhost:8000
# API directe d'un nœud : http://localhost:8101 (A), 8102 (B), 8103 (C)
make sub                     # capteurs du nœud A (mosquitto-clients requis) ; B : MQTT_PORT=1884, C : 1885
```

## Déploiement sur 3 PC (même réseau, ports 8101/8102/8103 ouverts)
Renseigner dans `.env` (identique sur les 3 PC) l'adresse de chaque nœud :
```
URL_A=http://<IP_PC1>:8101
URL_B=http://<IP_PC2>:8102
URL_C=http://<IP_PC3>:8103
```
| PC | Commande | Contenu |
|---|---|---|
| PC1 | `docker compose --profile pc1 up --build -d` | nœud A (broker local, capteurs, zone) + interface d'entrée |
| PC2 | `docker compose --profile pc2 up --build -d` | nœud B |
| PC3 | `docker compose --profile pc3 up --build -d` | nœud C |

Chaque nœud n'utilise que les adresses de **ses voisins directs** (A : `URL_B` ; B : `URL_A` et `URL_C` ;
C : `URL_B`) ; l'interface d'entrée utilise les trois. Il n'y a **plus de broker commun** : PC1 n'est plus
un point central. L'interface d'entrée peut aussi tourner seule (`--profile entree`) sur n'importe quel PC.
Ordre de démarrage libre. Le modèle prédictif (`ml/models/occupation.joblib`, facultatif) doit être présent sur
chaque PC qui exécute un nœud.

## Tests de panne et scénarios
```bash
docker compose stop zone-b       # B muet : A et C le voient « inconnu » après ~6 s ; l'entrée bascule sur un voisin
docker compose start zone-b
docker compose stop entree       # l'entrée tombe : les nœuds décident toujours (POST http://localhost:8101/api/demande)
uv run python scripts/scenarios.py   # scénarios automatisés (stabilité, concurrence, saturation, cascade A→B→C, zone B pleine, zone B hors service, pannes)
uv run python scripts/sim_cmd.py saturer A   # commandes de test, envoyées au broker du nœud concerné (voir BROKERS)
```

## Développement local sans Docker
```bash
uv sync
make parking                 # régénère config/parking.json
CONFIG_DIR=./config uv run pytest -q
```

## Où modifier quoi
| Dossier | Contenu | Propriétaire conseillé |
|---|---|---|
| `common/` | config, MQTT local, score, décision, prédicteur, appels HTTP | accord des 3 |
| `zone/zone_app/` | nœud fog : état, candidats, verrous, gossip, recherche en cascade, API | Membre 2 |
| `entree/` | interface d'entrée : passerelle d'affichage et tableau de bord | Membre 3 |
| `simulator/`, `docker-compose.yml`, `mosquitto/` | infra et capteurs simulés | Membre 1 |
| `ml/` | entraînement du modèle prédictif | Membre 3 |
| `config/` | plan du parking (voisinage des zones), poids, délais | accord des 3 |

## À faire ensuite
1. Ouvrir le CSV Kaggle, puis régler la section `csv` de `config/settings.yaml` et `MODE=csv` pour le simulateur.
2. Générer `config/parking.json` depuis le CSV (`scripts/`), à la place du jeu d'exemple.
3. Préparer `data/processed/occupation.csv`, puis `uv run python ml/train.py …`. Sans modèle, les nœuds utilisent l'occupation actuelle.
