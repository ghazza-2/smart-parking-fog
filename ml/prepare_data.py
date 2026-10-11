"""Prépare data/processed/occupation.csv pour ml/train.py à partir du CSV Kaggle.

Sortie : une ligne par zone et par pas de temps régulier
         timestamp, zone, taux_occupation (0 = vide, 1 = plein)

Refuse de produire un fichier si les relevés sont trop espacés pour former une série régulière.
Usage : python ml/prepare_data.py
"""
import sys

import pandas as pd

CONFIG = {
    "entree": "data/raw/smart_parking.csv",
    "sortie": "data/processed/occupation.csv",
    "col_temps": "Timestamp",
    "col_zone": "Parking_Lot_Section",
    "col_statut": "Occupancy_Status",
    "valeurs_occupe": ["Occupied"],
    "col_taux": None,             # Occupancy_Rate semble propre à chaque ligne, pas à la zone
    "zones": {"Zone A": "A", "Zone B": "B", "Zone C": "C"},  # vérifier avec inspect_data.py
    "pas": "5min",
}

c = CONFIG
df = pd.read_csv(c["entree"])
df["timestamp"] = pd.to_datetime(df[c["col_temps"]], errors="coerce")
df = df.dropna(subset=["timestamp"])

ecart = df["timestamp"].sort_values().diff().median()
if ecart > pd.Timedelta(c["pas"]) * 3:
    sys.exit(f"Relevés trop espacés (écart médian {ecart}) pour une série au pas de {c['pas']} : "
             "on ne peut pas reconstruire un taux d'occupation par zone en continu.\n"
             "Alternative : modèle entraîné ligne par ligne (heure, jour, zone -> occupé ou non).")

df["zone"] = df[c["col_zone"]].astype(str)
if c["zones"]:
    df["zone"] = df["zone"].map(c["zones"])
    df = df.dropna(subset=["zone"])

if c["col_taux"]:
    v = pd.to_numeric(df[c["col_taux"]], errors="coerce")
    df["valeur"] = v / 100 if v.max() > 1 else v
else:
    df["valeur"] = df[c["col_statut"]].astype(str).isin(c["valeurs_occupe"]).astype(float)
df = df.dropna(subset=["valeur"])

df["tranche"] = df["timestamp"].dt.floor(c["pas"])
agg = df.groupby(["zone", "tranche"])["valeur"].mean().clip(0, 1)

morceaux = []
for zone, s in agg.groupby(level="zone"):
    s = s.droplevel("zone")
    grille = pd.date_range(s.index.min(), s.index.max(), freq=c["pas"])
    # Petits trous (<= 6 pas) comblés ; les lignes NaN sont GARDÉES : train.py décale la cible
    # de N lignes, il faut donc une grille régulière sans suppression.
    s = s.reindex(grille).interpolate(limit=6)
    morceaux.append(pd.DataFrame({"timestamp": grille, "zone": zone, "taux_occupation": s.values}))

sortie = pd.concat(morceaux, ignore_index=True)
if sortie["taux_occupation"].isna().mean() > 0.5:
    sys.exit(f"{sortie['taux_occupation'].isna().mean():.0%} de valeurs vides : données trop lacunaires.")
sortie.to_csv(c["sortie"], index=False)

print(f"{len(sortie)} lignes écrites dans {c['sortie']}")
print("zones          :", sorted(sortie["zone"].unique()))
print("période        :", sortie["timestamp"].min(), "->", sortie["timestamp"].max())
print(f"valeurs vides  : {sortie['taux_occupation'].isna().mean():.1%}")
print(f"taux moyen     : {sortie['taux_occupation'].mean():.2f}")