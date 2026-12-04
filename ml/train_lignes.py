"""Modèle « ligne par ligne » : probabilité qu'une place d'une zone soit occupée à une heure/un jour donnés.
À utiliser quand les relevés sont trop espacés pour une série temporelle (cas du CSV Kaggle).

Usage  : python ml/train_lignes.py [chemin_csv] [--forcer]
Sortie : ml/models/occupation.joblib  (dict : modèle + correspondance des zones)

Le modèle n'est exporté que s'il fait mieux qu'une référence constante (taux d'occupation moyen
de l'entraînement), sauf avec --forcer. Sans modèle, chaque nœud de zone utilise l'occupation actuelle.
"""
import sys

import joblib
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss

CONFIG = {
    "col_temps": "Timestamp",
    "col_zone": "Parking_Lot_Section",
    "col_statut": "Occupancy_Status",
    "valeurs_occupe": ["Occupied"],
    "zones": {"Zone A": "A", "Zone B": "B", "Zone C": "C"},  # les autres sections sont ignorées
    "sortie": "ml/models/occupation.joblib",
}

c = CONFIG
args = [a for a in sys.argv[1:] if not a.startswith("--")]
forcer = "--forcer" in sys.argv
df = pd.read_csv(args[0] if args else "data/raw/smart_parking.csv")

df["timestamp"] = pd.to_datetime(df[c["col_temps"]], errors="coerce")
df["zone"] = df[c["col_zone"]].map(c["zones"])
ignorees = int(df["zone"].isna().sum())
df = df.dropna(subset=["timestamp", "zone"]).sort_values("timestamp").reset_index(drop=True)
print(f"{len(df)} lignes utilisées, {ignorees} ignorées (sections hors {sorted(c['zones'])})")

codes = {z: i for i, z in enumerate(sorted(set(c["zones"].values())))}
X = pd.DataFrame({"heure": df["timestamp"].dt.hour, "jour": df["timestamp"].dt.weekday,
                  "zone": df["zone"].map(codes)}).to_numpy()
y = df[c["col_statut"]].astype(str).isin(c["valeurs_occupe"]).astype(int).to_numpy()

coupe = int(len(df) * 0.8)  # découpage chronologique (df trié par date), jamais aléatoire
Xa, ya, Xt, yt = X[:coupe], y[:coupe], X[coupe:], y[coupe:]


def modele_neuf():
    return GradientBoostingClassifier(n_estimators=50, max_depth=2, learning_rate=0.05, random_state=0)


m = modele_neuf().fit(Xa, ya)
p_modele = m.predict_proba(Xt)[:, list(m.classes_).index(1)]
p_ref = [ya.mean()] * len(yt)

ll_m, ll_r = log_loss(yt, p_modele, labels=[0, 1]), log_loss(yt, p_ref, labels=[0, 1])
print(f"\n{'':18s}{'modèle':>10s}{'référence':>12s}")
print(f"{'log loss':18s}{ll_m:10.4f}{ll_r:12.4f}   (plus bas = mieux)")
print(f"{'Brier':18s}{brier_score_loss(yt, p_modele):10.4f}{brier_score_loss(yt, p_ref):12.4f}")
print(f"{'exactitude':18s}{accuracy_score(yt, p_modele > .5):10.3f}{accuracy_score(yt, [ya.mean() > .5] * len(yt)):12.3f}")

meilleur = ll_m < ll_r
print("\nVerdict :", "le modèle améliore la référence." if meilleur else
      "le modèle n'améliore PAS la référence (peu de signal dans les données).")
if meilleur or forcer:
    final = modele_neuf().fit(X, y)  # réentraîné sur toutes les données avant export
    joblib.dump({"modele": final, "zones": codes, "variables": ["heure", "jour", "zone"]}, c["sortie"])
    print(f"Modèle exporté dans {c['sortie']}")
else:
    print("Aucun modèle exporté : les nœuds de zone utiliseront l'occupation actuelle (relancer avec --forcer pour exporter quand même).")