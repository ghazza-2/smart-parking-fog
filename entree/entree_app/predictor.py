"""Occupation attendue d'une zone. Sans modèle exporté, repli sur l'occupation actuelle.

Deux formats de modèle sont reconnus :
- dict {modele, zones}  : train_lignes.py -> probabilité d'occupation selon heure, jour et zone ;
- modèle seul           : train.py       -> occupation à venir selon heure, jour et occupation actuelle.
"""
import os
from datetime import datetime


class Predicteur:
    def __init__(self, chemin):
        self.modele = None
        self.zones = None
        if chemin and os.path.exists(chemin):
            import joblib
            obj = joblib.load(chemin)
            if isinstance(obj, dict):
                self.modele, self.zones = obj["modele"], obj["zones"]
            else:
                self.modele = obj

    def predire(self, zone, occ_actuelle, quand=None):
        if self.modele is None:
            return occ_actuelle
        t = quand or datetime.now()
        if self.zones is not None:
            if zone not in self.zones:
                return occ_actuelle
            i = list(self.modele.classes_).index(1)
            p = float(self.modele.predict_proba([[t.hour, t.weekday(), self.zones[zone]]])[0][i])
        else:
            p = float(self.modele.predict([[t.hour, t.weekday(), occ_actuelle]])[0])
        return min(1.0, max(0.0, p))