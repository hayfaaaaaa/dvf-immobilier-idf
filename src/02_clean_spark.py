"""Étape 2 (version PySpark) : même nettoyage que 02_clean.py, traité avec Spark en mode local.

Sortie : data/processed/ventes_propres_spark.csv
(la version pandas ventes_propres.csv n'est PAS écrasée : on compare les deux ensuite
avec 02b_compare_pandas_spark.py).

Prérequis : Java 17 ou plus récent + `pip install pyspark`.
"""
import os
import sys
import time
from pathlib import Path

# Évite l'erreur « Python worker failed to connect » sous Windows
os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

from pyspark.sql import SparkSession, Window  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402
from pyspark.sql.types import DoubleType  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "ventes_propres_spark.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)

COLS = [
    "id_mutation", "date_mutation", "nature_mutation", "valeur_fonciere",
    "code_postal", "code_commune", "nom_commune", "code_departement",
    "type_local", "surface_reelle_bati", "nombre_pieces_principales",
    "surface_terrain", "longitude", "latitude",
]
NUM = ["valeur_fonciere", "surface_reelle_bati", "nombre_pieces_principales",
       "surface_terrain", "longitude", "latitude"]
TYPES = ["Appartement", "Maison"]

# Mêmes bornes que dans 02_clean.py
VALEUR_MIN, VALEUR_MAX = 20_000, 5_000_000
SURFACE_MIN, SURFACE_MAX = 9, 400
PRIX_M2_MIN, PRIX_M2_MAX = 1_000, 25_000
PIECES_MIN, PIECES_MAX = 1, 10

spark = (
    SparkSession.builder.appName("dvf-nettoyage")
    .master("local[*]")                              # utilise tous les cœurs de ton PC
    .config("spark.driver.memory", "4g")
    .config("spark.sql.shuffle.partitions", "16")
    .config("spark.sql.ansi.enabled", "false")       # un texte invalide devient null (comme pandas coerce)
    .config("spark.ui.showConsoleProgress", "false")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")


def load_raw():
    files = sorted(RAW.glob("*.csv*"))
    if not files:
        raise SystemExit("Aucun fichier dans data/raw/ : lance d'abord 01_download.py")
    frames = []
    for f in files:
        d = spark.read.csv(f.as_posix(), header=True, quote='"', escape='"')
        for c in COLS:                                # colonne absente -> null
            if c not in d.columns:
                d = d.withColumn(c, F.lit(None).cast("string"))
        frames.append(d.select(*COLS))
        print(f"  lu : {f.name}")
    out = frames[0]
    for d in frames[1:]:
        out = out.unionByName(d)
    return out


def log(label, df):
    n = df.count()
    print(f"  {label:<55} {n:>10,}".replace(",", " "))
    return n


def main():
    t0 = time.time()
    print(f"Spark {spark.version} | {spark.sparkContext.defaultParallelism} cœurs utilisés\n")
    df = load_raw()
    print()
    log("lignes brutes", df)

    df = df.filter(F.col("nature_mutation") == "Vente")
    df = df.filter(F.col("type_local").isin(TYPES)).cache()
    log("après filtre « Vente » + appartements / maisons", df)

    for c in NUM:
        df = df.withColumn(c, F.col(c).cast(DoubleType()))

    # Doublons dus aux parcelles : on additionne la surface de terrain, puis on dédoublonne
    key = ["id_mutation", "type_local", "surface_reelle_bati",
           "nombre_pieces_principales", "valeur_fonciere"]
    w = Window.partitionBy(*key)
    df = df.withColumn("surface_terrain", F.coalesce(F.sum("surface_terrain").over(w), F.lit(0.0)))
    df = df.dropDuplicates(key)
    log("après suppression des doublons de parcelles", df)

    # Mutations à un seul bien
    df = (df.withColumn("n_biens", F.count(F.lit(1)).over(Window.partitionBy("id_mutation")))
            .filter(F.col("n_biens") == 1).drop("n_biens"))
    log("après mutations à un seul bien", df)

    df = df.withColumn("date_mutation", F.to_date("date_mutation", "yyyy-MM-dd"))
    df = df.dropna(subset=["valeur_fonciere", "surface_reelle_bati", "date_mutation",
                           "nombre_pieces_principales", "latitude", "longitude",
                           "code_commune", "nom_commune"])
    log("après suppression des lignes incomplètes", df)

    df = (df.filter(F.col("valeur_fonciere").between(VALEUR_MIN, VALEUR_MAX))
            .filter(F.col("surface_reelle_bati").between(SURFACE_MIN, SURFACE_MAX))
            .filter(F.col("nombre_pieces_principales").between(PIECES_MIN, PIECES_MAX))
            .withColumn("prix_m2", F.round(F.col("valeur_fonciere") / F.col("surface_reelle_bati"), 2))
            .filter(F.col("prix_m2").between(PRIX_M2_MIN, PRIX_M2_MAX)))
    n = log("après filtrage des valeurs aberrantes", df)

    df = (df.withColumn("nombre_pieces_principales", F.col("nombre_pieces_principales").cast("int"))
            .withColumn("annee", F.year("date_mutation"))
            .withColumn("mois", F.month("date_mutation"))
            .select("id_mutation", "date_mutation", "valeur_fonciere", "code_postal",
                    "code_commune", "nom_commune", "code_departement", "type_local",
                    "surface_reelle_bati", "nombre_pieces_principales", "surface_terrain",
                    "longitude", "latitude", "prix_m2", "annee", "mois"))

    # toPandas() évite d'avoir besoin de winutils/Hadoop pour écrire sous Windows
    pdf = df.toPandas()
    pdf["date_mutation"] = pdf["date_mutation"].astype(str)
    pdf.to_csv(OUT, index=False)
    print(f"\nFichier Spark enregistré : {OUT} ({n:,} lignes) en {time.time() - t0:.0f} s".replace(",", " "))
    spark.stop()


if __name__ == "__main__":
    main()
