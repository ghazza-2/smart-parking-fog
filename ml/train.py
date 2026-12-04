"""Entraîne le modèle d'occupation future (≈ 20 min) et l'exporte pour les nœuds de zone.
Usage : uv run python ml/train.py data/processed/occupation.csv
Colonnes attendues : timestamp, zone, taux_occupation (un relevé régulier par zone)."""
import sys

import joblib
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error

HORIZON = 4  # nombre de pas (ex. 4 x 5 min = 20 min)

df = pd.read_csv(sys.argv[1], parse_dates=["timestamp"]).sort_values(["zone", "timestamp"])
df["cible"] = df.groupby("zone")["taux_occupation"].shift(-HORIZON)
df["heure"], df["jour"] = df["timestamp"].dt.hour, df["timestamp"].dt.weekday
df = df.dropna()

FEATURES = ["heure", "jour", "taux_occupation"]  # même ordre que predictor.py
seuil = df["timestamp"].quantile(0.8)            # découpage chronologique, jamais aléatoire
train, test = df[df["timestamp"] <= seuil], df[df["timestamp"] > seuil]

modele = GradientBoostingRegressor().fit(train[FEATURES].to_numpy(), train["cible"])  # numpy : comme predictor.py
print("MAE test :", mean_absolute_error(test["cible"], modele.predict(test[FEATURES].to_numpy())))
print("MAE référence (occupation actuelle) :", mean_absolute_error(test["cible"], test["taux_occupation"]))
joblib.dump(modele, "ml/models/occupation.joblib")
