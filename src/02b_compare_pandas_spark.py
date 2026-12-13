"""Compare le résultat du nettoyage pandas (02_clean.py) et PySpark (02_clean_spark.py).

À lancer après les deux scripts :  python src/02b_compare_pandas_spark.py
Écrit aussi le résultat dans reports/comparaison_pandas_spark.txt
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "data" / "processed" / "ventes_propres.csv"
S = ROOT / "data" / "processed" / "ventes_propres_spark.csv"
REPORT = ROOT / "reports" / "comparaison_pandas_spark.txt"
REPORT.parent.mkdir(exist_ok=True)

for f in (P, S):
    if not f.exists():
        raise SystemExit(f"Fichier introuvable : {f}\nLance d'abord 02_clean.py et 02_clean_spark.py")

DT = {"id_mutation": str, "code_commune": str, "code_departement": str, "code_postal": str}
a, b = pd.read_csv(P, dtype=DT), pd.read_csv(S, dtype=DT)

lines, ok = [], True


def check(label, va, vb, exact=False):
    global ok
    same = (va == vb) if exact else bool(np.isclose(va, vb, rtol=1e-6))
    ok &= same
    lines.append(f"{'OK  ' if same else 'DIFF'} {label:<42} pandas = {va:>18,.2f} | Spark = {vb:>18,.2f}".replace(",", " "))


check("nombre de lignes", len(a), len(b), exact=True)
check("ventes uniques (id_mutation)", a["id_mutation"].nunique(), b["id_mutation"].nunique(), exact=True)
sym = len(set(a["id_mutation"]) ^ set(b["id_mutation"]))
ok &= sym == 0
lines.append(f"{'OK  ' if sym == 0 else 'DIFF'} ventes présentes dans un seul des deux fichiers : {sym}")
for col in ["valeur_fonciere", "surface_reelle_bati", "surface_terrain"]:
    check(f"somme de {col}", a[col].sum(), b[col].sum())
check("prix_m2 médian", a["prix_m2"].median(), b["prix_m2"].median())
ya, yb = a.groupby("annee").size(), b.groupby("annee").size()
for y in sorted(set(ya.index) | set(yb.index)):
    check(f"ventes en {y}", int(ya.get(y, 0)), int(yb.get(y, 0)), exact=True)

verdict = ("RÉSULTAT : les deux versions donnent le même jeu de données." if ok
           else "RÉSULTAT : des écarts existent, voir les lignes DIFF ci-dessus.")
text = "\n".join(lines + ["", verdict])
print(text)
REPORT.write_text(text, encoding="utf-8")
print(f"\nRésultat enregistré : {REPORT}")
