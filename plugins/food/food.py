"""
What the user ate: `stewart --food`, which is how the agent logs it, and the foods it knows (data/food/README.md).

The agent says what it was in its own words, how much, and roughly what is in 100 g of it. That estimate tells the foods
of the database apart (boiled rice has a third of the energy of the raw one, which its package gives), and stands in
for it when there is no such food. The values of the database count otherwise, also for the vitamins and minerals.
"""
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from functools import cache

from utils.constants import DEFAULT_DATA_DIR, USER_STATE_DIR

FOODS = DEFAULT_DATA_DIR / "food" / "foods.db"
LOG = USER_STATE_DIR / "food.db"
USAGE = """stewart --food add [--at 'YYYY-MM-DD HH:MM'] 'NAME / DANISH NAME|GRAMS|KCAL|PROTEIN|FAT|CARBS|BRAND OR SHOP' ...
  (grams eaten, then estimates per 100 g of it as eaten; the last field only for a packaged product)
stewart --food show [YYYY-MM-DD [YYYY-MM-DD]]
stewart --food remove ID ..."""

NUTRIENTS = ["kcal", "protein_g", "fat_g", "saturated_g", "carbs_g", "sugar_g", "fibre_g", "salt_g", "vitamin_a_ug",
             "vitamin_d_ug", "vitamin_e_mg", "vitamin_c_mg", "vitamin_b1_mg", "vitamin_b2_mg", "niacin_mg", "vitamin_b6_mg",
             "folate_ug", "vitamin_b12_ug", "calcium_mg", "iron_mg", "magnesium_mg", "potassium_mg", "zinc_mg",
             "selenium_ug"]
MAIN = ["kcal", "protein_g", "fat_g", "carbs_g"]
ENERGY = {"protein_g": 4, "fat_g": 9, "carbs_g": 4}  # kcal per gram
SOURCES = {"frida": "Danish Food Composition Database", "usda": "USDA FNDDS", "off": "Open Food Facts"}

NAMED = 0.5  # how well a food's name must fit, of 1
# How far its energy may be from the estimate, as a part of it. A label either is of what was eaten, or it is not: that
# of rice gives the raw one, and that of a ready meal with rice something else.
FARTHEST, FARTHEST_LABEL = 0.4, 0.3
DANISH = 1.15  # what a food of the Danish database counts more than an American one
# Words that say the same of a food
SAME = {"cooked": "boiled", "kogt": "boiled", "kogte": "boiled", "ground": "mince", "minced": "mince", "hakket": "mince",
        "roasted": "roast", "stegt": "fried", "stegte": "fried", "potatoes": "potato", "tomatoes": "tomato", "rå": "raw"}
COOKED = {"boiled", "fried", "roast", "grilled", "grillet", "baked", "bagt", "steamed", "dampet", "ovnstegt"}
# What makes it another food, which is meant only if one of them is said
OTHERWISE = set("smoked røget cured salted saltet canned konserves dåse dried tørret pickled breaded paneret meatless".split())
STOP = set("a an and in of or the to with without as no not og i med uden af uspec average values".split())


@cache
def words(text: str) -> frozenset:
    found = set()
    for word in re.findall(r"[^\W\d_]+", text.lower()):
        if word not in STOP:
            word = SAME.get(word, word)
            found.add(word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word)
    return frozenset(found)


def fits(wanted: frozenset, name: frozenset, weight) -> float:
    """How well a food's name fits the wanted words, from 0 to 1; a rare word counts for more than a common one."""
    if not wanted or not name or "raw" in name and wanted & COOKED:
        return 0
    common = sum(map(weight, wanted & name))
    covered, used = common / sum(map(weight, wanted)), common / sum(map(weight, name))
    return covered * (0.6 + 0.4 * used)


def distance(estimate: dict, food) -> float:
    """How much of the energy is elsewhere than estimated, as a part of it."""
    away = sum(kcal * abs((food[name] or 0) - estimate[name]) for name, kcal in ENERGY.items())
    return away / (estimate["kcal"] + 50)


def best(names: list, estimate: dict, foods: list, farthest: float = FARTHEST):
    """The food that fits one of `names` and the estimate best, or None if none does."""
    ways = [words(name) for name in names]
    otherwise = any(way & OTHERWISE for way in ways)
    known = [[words(food["name"]), words(food["danish"])] for food in foods]
    common = Counter(word for both in known for word in frozenset.union(*both))

    def weight(word):
        # How it was cooked says less than what it is.
        return math.log(1 + len(foods) / (1 + common[word])) * (0.5 if word in COOKED else 1)

    found = []
    for food, both in zip(foods, known):
        name = max(fits(way, other, weight) for way in ways for other in both)
        if name >= NAMED:
            away = distance(estimate, food)
            if away <= farthest:
                score = name / (1 + (away / farthest) ** 2) * (DANISH if food["source"] == "frida" else 1)
                if not otherwise and any(other & OTHERWISE for other in both):
                    score *= 0.6
                found.append((score, food))
    return max(found, key=lambda one: one[0])[1] if found else None


def look_up(names: list, estimate: dict, sold: str = "") -> tuple:
    """
    What is in 100 g of a food, and the databases' names for it. The label of a product only has the main values: the
    vitamins and minerals are those of the same food without a brand.
    """
    with closing(sqlite3.connect(f"file:{FOODS}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        food = best(names, estimate, db.execute("SELECT * FROM foods WHERE source != 'off'").fetchall())
        product = None
        if sold:
            brand = words(sold)
            product = best(names, estimate, [row for row in db.execute("SELECT * FROM foods WHERE source = 'off'")
                                             if brand & words(row["sold"])], FARTHEST_LABEL)
    values, sources = dict(estimate), []
    for found in filter(None, (food, product)):
        values |= {name: found[name] for name in NUTRIENTS if found[name] is not None}
        seller = f" ({found['sold']})" if found["sold"] else ""
        sources.append(f"{found['name']}{seller}, {SOURCES[found['source']]}")
    return values, sources[::-1]


def parse(item: str) -> tuple:
    """The names, grams, estimate per 100 g and brand or shop in 'NAME / DANISH NAME|GRAMS|KCAL|PROTEIN|FAT|CARBS|BRAND'."""
    name, *rest = (part.strip() for part in item.split("|"))
    numbers, sold = rest[:5], rest[5] if len(rest) > 5 else ""
    try:
        grams, *estimate = (float(re.sub(r"[^\d.,-]", "", part).replace(",", ".")) for part in numbers)
        if not name or len(estimate) != 4 or not 0 < grams <= 10000 or min(estimate) < 0:
            raise ValueError
    except ValueError:
        raise ValueError(f"Not understood: {item!r}\n{USAGE}") from None
    return [part.strip() for part in name.split(" / ")], grams, dict(zip(MAIN, estimate)), sold


def _log() -> sqlite3.Connection:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(LOG, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE IF NOT EXISTS eaten (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, "
               "name TEXT NOT NULL, grams REAL NOT NULL, source TEXT NOT NULL, nutrients TEXT NOT NULL)")
    return db


def add(items: list, at: datetime | None = None) -> list:
    """Logs what was eaten; all of it or, if one of `items` is not understood, nothing."""
    looked_up = [(names, grams, *look_up(names, estimate, sold)) for names, grams, estimate, sold in map(parse, items)]
    at = (at or datetime.now()).strftime("%Y-%m-%d %H:%M")
    added = []
    with closing(_log()) as db, db:
        for names, grams, per_100, sources in looked_up:
            nutrients = {name: round(per_100[name] * grams / 100, 2) for name in NUTRIENTS if per_100.get(name) is not None}
            source = " + ".join(sources) or "estimated"
            id = db.execute("INSERT INTO eaten (at, name, grams, source, nutrients) VALUES (?, ?, ?, ?, ?)",
                            (at, names[0], grams, source, json.dumps(nutrients))).lastrowid
            added.append({"id": id, "at": at, "name": names[0], "grams": grams, "source": source, **nutrients})
    return added


def eaten(start: date, end: date | None = None) -> list:
    """What was eaten from `start` to `end`, both included, in the order of time."""
    if not LOG.exists():
        return []
    with closing(_log()) as db:
        return [{**{name: row[name] for name in ("id", "at", "name", "grams", "source")}, **json.loads(row["nutrients"])}
                for row in db.execute("SELECT * FROM eaten WHERE date(at) BETWEEN ? AND ? ORDER BY at, id",
                                      (str(start), str(end or start)))]


def remove(ids: list) -> int:
    with closing(_log()) as db, db:
        return sum(db.execute("DELETE FROM eaten WHERE id = ?", (id,)).rowcount for id in ids)


def total(foods: list, names: list = NUTRIENTS) -> dict:
    return {name: round(sum(food.get(name, 0) for food in foods), 0 if name == "kcal" else 1) for name in names}


def _brief(food: dict) -> dict:
    return {**{name: food[name] for name in ("id", "at", "name", "grams", "source")}, **total([food], MAIN)}


def run(arguments: list) -> dict:
    """`stewart --food ARGUMENTS`"""
    command, *rest = arguments or [""]
    if command == "add" and rest:
        at = None
        if rest[0] == "--at" and len(rest) > 2:
            at = datetime.fromisoformat(rest[1] if len(rest[1]) > 5 else f"{date.today()} {rest[1]:0>5}")
            rest = rest[2:]
        added = add(rest, at)
        day = date.fromisoformat(added[0]["at"][:10])
        summary = ", ".join(f"{food['name']} {food['grams']:g} g" for food in added)
        return {"summary": f"{summary}: {sum(food['kcal'] for food in added):.0f} kcal", "logged": list(map(_brief, added)), "total_of_the_day": total(eaten(day), MAIN)}
    if command == "show" and len(rest) <= 2:
        start, end = [*map(date.fromisoformat, rest), date.today(), date.today()][:2] if len(rest) != 1 else [date.fromisoformat(rest[0])] * 2
        foods = eaten(start, end)
        if start == end:
            unknown = [food["name"] for food in foods if "iron_mg" not in food]
            return {"day": str(start), "eaten": list(map(_brief, foods)), "total": total(foods),
                    **({"total_lacks_the_vitamins_and_minerals_of": unknown} if unknown else {})}
        days = {str(start + timedelta(days=n)): [] for n in range((end - start).days + 1)}
        for food in foods:
            days[food["at"][:10]].append(food)
        logged = {day: total(foods, MAIN) for day, foods in days.items() if foods}
        average = {name: round(value / max(len(logged), 1), 1) for name, value in total(foods).items()}
        return {"days": logged, "average_of_the_days_logged": average}
    if command == "remove" and rest:
        return {"removed": remove([int(id) for id in rest])}
    raise ValueError(USAGE)
