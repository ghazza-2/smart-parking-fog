# Contrat des messages MQTT (JSON)

Source de vérité : `common/topics.py`. Tout changement de format = pull request relue par les 3 membres.

| Topic | Émetteur → récepteur | Contenu |
|---|---|---|
| `parking/{Z}/telemetrie/{place}` (retenu) | simulateur → zone | `{etat: libre\|occupe, ts}` |
| `parking/{Z}/demande` | entrée → zone | `{req_id, type}` |
| `parking/{Z}/reponse` | zone → entrée | `{req_id, zone, via_voisins, places:[{id, zone, score, occ_zone}]}` |
| `parking/{V}/voisin/demande` | zone pleine → voisin | `{req_id, de, type}` |
| `parking/{Z}/voisin/reponse` | voisin → zone pleine | `{req_id, zone, places:[…]}` |
| `parking/{Z}/verrou` | entrée → zone propriétaire | `{req_id, place_id, ttl}` |
| `parking/{Z}/verrou/ack` | zone → entrée | `{req_id, place_id, ok}` |
| `parking/entree/affichage` | entrée → écran/téléphone | `{message, zone?, place?}` |
| `parking/{Z}/heartbeat` | zone → tous | `{zone, ts}` |

## Règles
- `score` = score partiel de la zone (distances, occupation de zone, manœuvre). L'entrée ajoute `w5 × occupation prévue` et une petite pénalité hors zone souhaitée.
- Zone pleine : elle interroge ses voisins directs (un seul niveau) et renvoie leurs places à l'entrée.
- Le verrou est pris auprès de la zone **propriétaire de la place**, même si ce n'est pas la zone souhaitée.
