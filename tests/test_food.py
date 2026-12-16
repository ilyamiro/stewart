import sqlite3
import subprocess
import sys
import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from tests.helpers import api, manager, plugin
from utils import tools
from utils.lang import en, ru

food = tools.load("food")

RICE = "boiled rice / kogte ris|350|130|2.7|0.3|28"
PORK = "fried pork / stegt svinekød|200|240|27|14|0"


def found(item):
    names, _, estimate, sold = food.parse(item)
    return food.look_up(names, estimate, sold)


class LookedUp(unittest.TestCase):
    def test_every_source_is_there(self):
        with sqlite3.connect(food.FOODS) as db:
            counts = dict(db.execute("SELECT source, count(*) FROM foods GROUP BY source"))
        self.assertEqual(counts.keys(), food.SOURCES.keys())
        self.assertGreater(min(counts.values()), 1000)

    def test_eaten_boiled_not_raw(self):
        # The labels of Lidl's rice give the raw one.
        for item in (RICE, RICE + "|Lidl", "ris|350|130|2.7|0.3|28|Lidl"):
            with self.subTest(item):
                values, sources = found(item)
                self.assertAlmostEqual(values["kcal"], 133, delta=5)
                self.assertEqual(sources, ["Rice, boiled, Danish Food Composition Database"])

    def test_weighed_raw(self):
        values, sources = found("basmati rice, raw / basmatiris|100|350|8|1|77|Lidl")
        self.assertAlmostEqual(values["kcal"], 350, delta=15)
        self.assertIn("Lidl", sources[0])

    def test_fried_meat_is_not_raw(self):
        self.assertEqual(found(PORK)[1], ["Pork, USDA FNDDS"])

    def test_smoked_only_if_said(self):
        self.assertEqual(found("cooked pork / kogt svinekød|200|240|27|14|0")[1], ["Pork, USDA FNDDS"])
        self.assertIn("smoked", found("smoked salmon / røget laks|80|180|23|10|0")[1][0])

    def test_either_language(self):
        for item in ("rye bread|100|210|6|1.5|40", "rugbrød|100|210|6|1.5|40"):
            self.assertIn("Rye bread", found(item)[1][0])

    def test_a_label_and_the_vitamins_of_such_food(self):
        values, sources = found("liver pâté / leverpostej|30|250|10|21|5|Stryhns")
        self.assertIn("Stryhns", sources[0])
        self.assertIn("Danish Food Composition Database", sources[1])
        self.assertGreater(values["vitamin_a_ug"], 1000)

    def test_unknown_food_is_estimated(self):
        self.assertEqual(found("syrniki|200|220|13|10|20"), ({"kcal": 220, "protein_g": 13, "fat_g": 10, "carbs_g": 20}, []))

    def test_how_it_is_written(self):
        self.assertEqual(food.parse("ris | 350 g | 130 kcal | 2,7 | 0.3 | 28"),
                         (["ris"], 350, {"kcal": 130, "protein_g": 2.7, "fat_g": 0.3, "carbs_g": 28}, ""))
        for wrong in ("rice", "rice|350", "rice|a lot|130|3|0|28", "|350|130|3|0|28", "rice|0|130|3|0|28"):
            with self.subTest(wrong), self.assertRaises(ValueError):
                food.parse(wrong)


class Logged(unittest.TestCase):
    def setUp(self):
        food.LOG.unlink(missing_ok=True)
        self.addCleanup(food.LOG.unlink, missing_ok=True)

    def test_logged_shown_and_removed(self):
        result = food.run(["add", RICE, PORK])
        self.assertEqual([one["grams"] for one in result["logged"]], [350, 200])
        self.assertAlmostEqual(result["total_of_the_day"]["kcal"], 850, delta=30)
        self.assertRegex(result["summary"], r"^boiled rice 350 g, fried pork 200 g: 8\d\d kcal$")
        day = food.run(["show"])
        self.assertEqual(day["total"]["kcal"], result["total_of_the_day"]["kcal"])
        self.assertGreater(day["total"]["iron_mg"], 0)
        self.assertEqual(food.run(["remove", str(result["logged"][0]["id"])]), {"removed": 1})
        self.assertEqual([one["name"] for one in food.run(["show"])["eaten"]], ["fried pork"])

    def test_unknown_vitamins_are_told(self):
        food.run(["add", RICE, "syrniki|200|220|13|10|20"])
        self.assertEqual(food.run(["show"])["total_lacks_the_vitamins_and_minerals_of"], ["syrniki"])

    def test_earlier(self):
        self.assertEqual(food.run(["add", "--at", "8:05", RICE])["logged"][0]["at"], f"{date.today()} 08:05")
        food.run(["add", "--at", "2026-12-01 19:30", RICE])
        food.run(["add", "--at", "2026-12-03 19:30", RICE, RICE])
        days = food.run(["show", "2026-12-01", "2026-12-04"])
        self.assertEqual(list(days["days"]), ["2026-12-01", "2026-12-03"])
        self.assertAlmostEqual(days["average_of_the_days_logged"]["kcal"], 1.5 * days["days"]["2026-12-01"]["kcal"], delta=2)

    def test_all_or_nothing(self):
        with self.assertRaises(ValueError):
            food.run(["add", RICE, "pork"])
        self.assertEqual(food.run(["show"])["eaten"], [])

    def test_usage(self):
        for wrong in ([], ["add"], ["remove"], ["eat", RICE]):
            with self.subTest(wrong), self.assertRaises(ValueError):
                food.run(wrong)


class Plugin(unittest.TestCase):
    setUp = Logged.setUp

    def said(self, day):
        with mock.patch.object(api, "say") as say, mock.patch.object(api, "show"):
            plugin("food.actions").calories(command=SimpleNamespace(parameters={"day": day}))
        return say.call_args.args[0]

    def test_calories(self):
        self.assertEqual(self.said("today"), "За сегодня пока ничего не записано, сэр.")
        food.add([RICE])
        food.add([PORK], datetime.now() - timedelta(days=1))
        self.assertRegex(self.said("today"), r"^Калорий за сегодня: 46\d\. Белки 12, ")
        self.assertRegex(self.said("yesterday"), r"^Калорий за вчера: 38\d\. ")

    def test_phrases(self):
        for lang, helpers, phrase, day in (
                ("ru", ru, "сколько калорий", "today"), ("ru", ru, "сколько калорий я сегодня съел", "today"),
                ("ru", ru, "сколько я вчера съел", "yesterday"), ("en", en, "how many calories today", "today"),
                ("en", en, "how many calories did i eat yesterday", "yesterday"),
                ("ru", ru, "я съел триста граммов риса", None), ("ru", ru, "сколько калорий в банане", None),
                ("en", en, "how many calories in a banana", None)):
            with self.subTest(phrase):
                commands = manager(lang)
                tokens, matches = commands.match(phrase)
                understood = commands.understood(tokens, matches, helpers.is_quantity)
                self.assertEqual([match.command.parameters["day"] for match, _ in matches] if understood else None,
                                 [day] if day else None)

    def test_the_agent_is_told_how(self):
        notes = plugin("food.actions").notes
        for request in ("я съел триста пятьдесят граммов риса", "и ещё грамм двести свинины", "I just ate some rice",
                        "i had a burger for twelve crowns", "два куска пиццы и стакан колы",
                        "что я ел вчера", "хватает ли мне витаминов"):
            with self.subTest(request):
                self.assertIn("stewart --food add", notes(request))
        for request in ("сделай громче", "какая погода", "open the great gatsby"):
            self.assertEqual(notes(request), "")
        self.assertIn("Logged today: nothing", notes("я съел рис"))
        id = food.add([RICE])[0]["id"]
        self.assertRegex(notes("я съел рис"), rf"boiled rice 350 g, 46\d kcal \(id {id}\)\. Total: kcal 46\d")

    def test_the_command(self):
        done = subprocess.run([sys.executable, "main.py", "--food", "add", RICE], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(food.eaten(date.today())), 1)
        wrong = subprocess.run([sys.executable, "main.py", "--food", "add", "rice"], capture_output=True, text=True)
        self.assertNotEqual(wrong.returncode, 0)
        self.assertIn("Not understood", wrong.stderr)
