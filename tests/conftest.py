import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
for chemin in (RACINE, RACINE / "zone", RACINE / "entree", RACINE / "simulator"):
    sys.path.insert(0, str(chemin))
