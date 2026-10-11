# Smart Parking distribué en Fog Computing

3 nœuds de zone (un par PC) + un nœud d'entrée au portail, communiquant en MQTT, le tout sous Docker.

```
Conducteur → interface d'entrée (choix de la zone)
                 │  décision finale + modèle prédictif + verrou + affichage
        ┌────────┼────────┐
     Zone A ◄► Zone B ◄► Zone C      (zone pleine → interroge ses voisins)
```

## Démarrage rapide (une machine)
```bash
cp .env.example .env
make up                      # docker compose --profile all up --build -d
# interface d'entrée : http://localhost:8000
make sub                     # voir les messages MQTT (mosquitto-clients requis)
```

## Déploiement sur 3 PC (même réseau, IP du PC1 fixe, ports 1883 et 8000 ouverts sur PC1)
| PC | Commande |
|---|---|
| PC1 | `docker compose --profile pc1 up --build -d` (broker + zone A + entrée) |
| PC2 | `MQTT_HOST=<IP_PC1> docker compose --profile pc2 up --build -d` (zone B) |
| PC3 | `MQTT_HOST=<IP_PC1> docker compose --profile pc3 up --build -d` (zone C) |

Ordre de démarrage libre : les nœuds se reconnectent au broker tout seuls.

## Tests de panne (démonstration)
```bash
docker compose stop zone-b     # zone B muette : exclue après ~6 s, l'entrée interroge ses voisins
docker compose start zone-b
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
| `common/` | topics, config, MQTT, score | accord des 3 |
| `simulator/`, `docker-compose.yml`, `mosquitto/` | infra et capteurs simulés | Membre 1 |
| `zone/zone_app/` | état, candidats, voisins, verrous | Membre 2 |
| `entree/`, `ml/` | décision, modèle, interface | Membre 3 |
| `config/` | plan du parking, poids, délais | accord des 3 |

## À faire ensuite
1. Ouvrir le CSV Kaggle, puis régler la section `csv` de `config/settings.yaml` et `MODE=csv` pour le simulateur.
2. Générer `config/parking.json` depuis le CSV (`scripts/`), à la place du jeu d'exemple.
3. Préparer `data/processed/occupation.csv`, puis `uv run python ml/train.py …`. Sans modèle, l'entrée utilise l'occupation actuelle.
4. Ajouter des scénarios de panne automatisés dans `tests/`.

Format des messages : `docs/messages.md`.
