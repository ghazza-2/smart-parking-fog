"""Diagnostic du CSV : taille, période, espacement des relevés, valeurs des colonnes clés.
Usage : python ml/inspect_data.py [chemin_csv]"""
import sys

import pandas as pd

chemin = sys.argv[1] if len(sys.argv) > 1 else "data/raw/smart_parking.csv"
df = pd.read_csv(chemin)
t = pd.to_datetime(df["Timestamp"], errors="coerce")

print(f"lignes : {len(df)}   horodatages invalides : {t.isna().sum()}")
print(f"période : {t.min()} -> {t.max()}")
ecarts = t.sort_values().diff().dropna()
print(f"écart médian entre deux lignes : {ecarts.median()}")
print(f"lignes par jour (moyenne) : {len(df) / max((t.max() - t.min()).days, 1):.1f}")

for col in ("Parking_Lot_Section", "Occupancy_Status"):
    print(f"\n{col} :")
    print(df[col].value_counts(dropna=False).to_string())

print("\nOccupancy_Rate (min / moyenne / max) :",
      df["Occupancy_Rate"].agg(["min", "mean", "max"]).round(3).tolist())
print("Parking_Spot_ID :", df["Parking_Spot_ID"].nunique(), "valeurs distinctes")

ok = ecarts.median() <= pd.Timedelta("15min")
print("\nVerdict :", "série temporelle exploitable (pas de 5 min)" if ok
      else "relevés trop espacés pour une série temporelle de 5 min")