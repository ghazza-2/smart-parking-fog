# Contrat des échanges

Architecture décentralisée : **un PC = un nœud fog autonome**. Il y a trois niveaux d'échanges, et
**aucun broker partagé entre les PC**.

| Niveau | Protocole | Qui parle à qui |
|---|---|---|
| Capteurs | MQTT, broker **local** de chaque PC | simulateur/capteurs ⇄ nœud de zone du même PC |
| Pair-à-pair | HTTP/JSON direct | nœud ⇄ ses **voisins directs** uniquement |
| Affichage | HTTP/JSON | interface d'entrée ⇄ nœuds (lecture + relais de la demande) |

Sources de vérité : `common/topics.py` (MQTT local) et `zone/zone_app/main.py` (HTTP). Tout changement de
format = pull request relue par les 3 membres.

## 1. Bus MQTT local (un broker par PC, jamais partagé)

| Topic | Émetteur → récepteur | Contenu |
|---|---|---|
| `parking/{Z}/telemetrie/{place}` (retenu) | simulateur → nœud Z | `{etat: libre\|occupe, ts, cause?, type?}` |
| `parking/{Z}/attribution` | nœud Z → simulateur Z | `{place, type}` : une de nos places vient d'être verrouillée |
| `parking/simulateur/commande` | outil de test → simulateur | `{cmd, zone\|cible}` (voir `scripts/sim_cmd.py`) |

## 2. API pair-à-pair (HTTP, entre voisins directs)

Un nœud n'appelle que les voisins listés dans `config/parking.json` (adresses dans `VOISINS_URLS`).

| Route | Corps | Réponse |
|---|---|---|
| `POST /pair/gossip` | `{de, libres, total}` : heartbeat **et** gossip dans un même message | `{de, libres, total}` du voisin |
| `POST /pair/recherche` | `{req_id, de, type, visites[], budget_s, ttl}` | `{zone, places:[{id, zone, score, occ_zone, chemin[]}]}` |
| `POST /pair/verrou` | `{req_id, de, place_id, ttl, type, chemin[]}` | `{ok}` |

### Recherche en cascade (`/pair/recherche`)
1. Le nœud A reçoit la demande d'un client. S'il a des places adaptées, il décide seul : **aucun message**.
2. Sinon il interroge ses voisins directs vivants (ceux annoncés pleins ne sont écartés que s'ils ne peuvent pas
   relayer plus loin).
3. Un voisin qui a des places répond avec elles. Sinon, **il interroge à son tour ses propres voisins**
   (B interroge C, et ainsi de suite), puis renvoie ce qu'il a trouvé.
4. `visites` : nœuds déjà interrogés (jamais rappelés, pas de boucle) ; `ttl` : sauts restants
   (`max_sauts`) ; `budget_s` : temps accordé au voisin, réduit de `marge_saut_s` à chaque saut ; un `req_id`
   n'est traité qu'une fois par nœud.
5. `chemin` : nœuds traversés depuis le voisin interrogé jusqu'au propriétaire de la place
   (ex. `["B", "C"]` : la place est en C, joignable via B).

### Verrou relayé (`/pair/verrou`)
A choisit la meilleure place (score de zone + occupation prévue + pénalité hors zone), puis envoie le verrou
au premier nœud du `chemin` avec la suite du chemin dans `chemin`. Chaque nœud relaie au suivant ; le
**propriétaire de la place** (dernier nœud, `chemin` vide) tranche et la réponse `{ok}` remonte le chemin.
Si le verrou échoue, A essaie la place suivante, puis relance une recherche.

## 3. API des nœuds utilisée par l'interface d'entrée

| Route (nœud de zone) | Rôle |
|---|---|
| `POST /api/demande` `{type, zone_souhaitee?}` | décision complète pour un conducteur → `{statut, zone, place, chemin, via_voisins, …}` |
| `POST /api/depart` `{place}` | simule le départ d'un véhicule (nœud propriétaire de la place) |
| `GET /api/etat` | état du nœud : places, voisins (heartbeat, gossip), décisions, événements, compteurs |

L'interface d'entrée (`GET /`, `/api/etat`, `POST /api/demande`, `POST /api/depart`, `/api/parking`) ne prend
aucune décision : elle transmet la demande au nœud de la zone choisie (ou, s'il est hors ligne, à un de
ses voisins directs) et agrège les états pour la vue d'ensemble.

## 4. Trace des messages (vue « Wireshark »)
Chaque nœud enregistre ce qu'il envoie à ses voisins (`zone_app/trace.py`) : pour chaque appel, une ligne
**requête** (source ➜ destination, contenu) et une ligne **réponse** (destination ➜ source, contenu, durée).
La trace est publiée dans `GET /api/etat` (`trace`) ; l'entrée y ajoute ses propres échanges avec les nœuds
(type `demande`), recale les horodatages de chaque PC sur son horloge, puis affiche le tout dans le
tableau « Messages échangés entre les nœuds » (heartbeat/gossip masqués par défaut). Les liens du schéma réseau
s'illuminent pendant 4 s après chaque message.

## Règles
- `score` = score partiel de la zone (distances, occupation de zone, manœuvre). Le nœud qui décide ajoute
  `w5 × occupation prévue` et une petite pénalité hors zone souhaitée.
- Le verrou est pris auprès du nœud **propriétaire de la place**, même si ce n'est pas la zone souhaitée.
- Un voisin silencieux plus de `heartbeat_timeout_s` est « inconnu » : il n'est plus interrogé.
