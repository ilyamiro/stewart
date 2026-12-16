#!/usr/bin/env nix-shell
#!nix-shell -i python3 -p "python3.withPackages (p: [ p.openpyxl p.python-dotenv ])"
"""
Builds data/food/foods.db, the foods that plugins/food/food.py knows, from open databases (see data/food/README.md):

    scripts/build_foods.py FOLDER

What is not in FOLDER yet is downloaded to it; of Open Food Facts (1.5 GB) only the products used here are kept.
All values are per 100 g, or per 100 ml where a label gives them so.
"""
import csv
import gzip
import io
import re
import sqlite3
import sys
import urllib.request
import zipfile
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils import tools  # noqa: E402

food = tools.load("food")
FOODS, NUTRIENTS = food.FOODS, food.NUTRIENTS

# Newer versions: https://data.dtu.dk (search for "Danish Food Composition Database"), https://fdc.nal.usda.gov/download-datasets
FRIDA = ("frida.xlsx", "https://ndownloader.figshare.com/files/65016537")
USDA = ("fndds.zip", "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_survey_food_csv_2024-10-31.zip")
PRODUCTS = ("products.tsv", "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz")
AGENT = {"User-Agent": "Mozilla/5.0 (food data builder)"}

# ParameterID, in the order of NUTRIENTS; energy, protein and carbohydrates as labels give them: the other columns for
# them do not agree with each other for every tenth food, such as boiled rice.
FRIDA_IDS = [359, 317, 141, 248, 318, 245, 168, 327, 12, 126, 135, 47, 37, 39, 294, 40, 143, 38, 108, 162, 184, 165, 274, 230]
# Groups that nobody eats as they are: infant food and the trade's ingredients, with the groups in them
FRIDA_LEFT_OUT = {134, 195, 197, 198}
USDA_IDS = [208, 203, 204, 606, 205, 269, 291, 307, 320, 328, 323, 401, 404, 405, 406, 415, 417, 418, 301, 303, 304, 306, 309, 317]
# The labels have only these
LABEL = {"kcal": "energy-kcal_100g", "protein_g": "proteins_100g", "fat_g": "fat_100g", "saturated_g": "saturated-fat_100g",
         "carbs_g": "carbohydrates_100g", "sugar_g": "sugars_100g", "fibre_g": "fiber_100g", "salt_g": "salt_100g"}
KEPT = ["code", "product_name", "brands", "stores", "countries_tags", *LABEL.values()]


def fetch(folder: Path, source: tuple) -> Path:
    path = folder / source[0]
    if not path.exists():
        print(f"Downloading {source[1]}")
        with urllib.request.urlopen(urllib.request.Request(source[1], headers=AGENT)) as response:
            path.write_bytes(response.read())
    return path


def number(value) -> float | None:
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def frida(path: Path):
    book = openpyxl.load_workbook(path, read_only=True)
    parents = {int(row[3]): int(row[0]) for row in book["FoodGroup"].iter_rows(min_row=2, values_only=True) if row[3]}

    def left_out(group):
        while group not in FRIDA_LEFT_OUT and parents.get(group, group) != group:
            group = parents[group]
        return group in FRIDA_LEFT_OUT

    groups = {row[2]: int(row[10]) for row in book["Food"].iter_rows(min_row=2, values_only=True) if row[10]}
    rows = book["Data_Table"].iter_rows(min_row=4, values_only=True)
    columns = [next_row.index(id) for next_row in [list(next(rows))] for id in FRIDA_IDS]
    for row in rows:
        if row[2] and not left_out(groups.get(row[2], 0)):
            yield "frida", str(row[2]), row[1], row[0], "", [number(row[column]) for column in columns]


def usda(path: Path):
    with zipfile.ZipFile(path) as archive:
        def table(name):
            found = next(file for file in archive.namelist() if file.endswith("/" + name))
            return csv.DictReader(io.TextIOWrapper(archive.open(found), "utf-8"))

        amounts = {}
        for row in table("food_nutrient.csv"):
            amounts.setdefault(row["fdc_id"], {})[int(row["nutrient_id"])] = number(row["amount"])
        for row in table("food.csv"):
            values = dict(zip(NUTRIENTS, (amounts.get(row["fdc_id"], {}).get(id) for id in USDA_IDS)))
            # Their carbohydrates include the fibre and their salt is sodium, in mg.
            values["carbs_g"] = round(max((values["carbs_g"] or 0) - (values["fibre_g"] or 0), 0), 4)
            values["salt_g"] = round((values["salt_g"] or 0) * 2.5 / 1000, 4)
            name = re.sub(r",? (NFS|NS as to [^,;]+)", "", row["description"])
            yield "usda", row["fdc_id"], name, "", "", list(values.values())


def plausible(values: dict) -> bool:
    """Whether a label's energy goes with what is in the food: the products are typed in by volunteers."""
    kcal, protein, fat, carbs = (values[name] for name in ("kcal", "protein_g", "fat_g", "carbs_g"))
    if None in (kcal, protein, fat, carbs) or min(protein, fat, carbs) < 0 or protein + fat + carbs > 105 or kcal > 902:
        return False
    return abs(4 * protein + 9 * fat + 4 * carbs - kcal) < max(40, 0.25 * kcal)


def products(path: Path):
    """What is sold in Denmark, and Lidl's products of all countries but the USA: its brands are the same in Europe."""
    csv.field_size_limit(10 ** 9)
    if not path.exists():
        print(f"Reading {PRODUCTS[1]}, this takes some minutes")
        with urllib.request.urlopen(urllib.request.Request(PRODUCTS[1], headers=AGENT)) as response, \
                path.with_suffix(".part").open("w", encoding="utf-8", newline="") as kept:
            lines = io.TextIOWrapper(gzip.GzipFile(fileobj=response), "utf-8", errors="replace", newline="\n")
            writer = csv.DictWriter(kept, KEPT, delimiter="\t", extrasaction="ignore")
            writer.writeheader()
            for row in csv.DictReader((line.replace("\0", "") for line in lines), delimiter="\t", quoting=csv.QUOTE_NONE):
                if "en:denmark" in (row["countries_tags"] or "").split(",") or (
                        "lidl" in f"{row['stores']} {row['brands']}".lower() and row["countries_tags"] != "en:united-states"):
                    writer.writerow(row)
        path.with_suffix(".part").rename(path)
    seen = set()
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            values = {name: number(row.get(LABEL.get(name))) for name in NUTRIENTS}
            name = " ".join((row["product_name"] or "").split())
            sold = ", ".join(dict.fromkeys(part.strip() for part in f"{row['brands']},{row['stores']}".split(",") if part.strip()))
            same = (name.lower(), sold.lower(), values["kcal"])
            if name and sold and same not in seen and plausible(values):
                seen.add(same)
                yield "off", row["code"], name[:120], "", sold[:120], list(values.values())


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    rows = [*frida(fetch(folder, FRIDA)), *usda(fetch(folder, USDA)), *products(folder / PRODUCTS[0])]
    FOODS.parent.mkdir(parents=True, exist_ok=True)
    FOODS.unlink(missing_ok=True)
    db = sqlite3.connect(FOODS)
    db.execute(f"CREATE TABLE foods (source TEXT, code TEXT, name TEXT, danish TEXT, sold TEXT, {', '.join(f'{name} REAL' for name in NUTRIENTS)})")
    db.executemany(f"INSERT INTO foods VALUES ({', '.join('?' * (5 + len(NUTRIENTS)))})",
                   [(*food, *values) for *food, values in rows if values[0] is not None])
    db.commit()
    db.execute("VACUUM")
    print(*db.execute("SELECT source, count(*) FROM foods GROUP BY source"), f"{FOODS}: {FOODS.stat().st_size / 1e6:.1f} MB")
    db.close()


if __name__ == "__main__":
    main()
