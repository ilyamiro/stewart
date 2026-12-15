import unittest
from datetime import datetime
from unittest import mock

import tests.helpers  # noqa: F401  (loads the app first)
from utils.lang import en, ru


class FindNum(unittest.TestCase):
    def check(self, lang, cases):
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(lang.find_num(text), expected)

    def test_english(self):
        self.check(en, {
            "": [], "louder please": [], "five": [5], "twenty five": [25], "twenty-five percent": [25],
            "one hundred": [100], "a hundred": [100], "two hundred and five": [205],
            "one hundred twenty five": [125], "100": [100], "0": [0], "to zero": [0],
            "one hour twenty five minutes": [1, 25], "five minutes and thirty seconds": [5, 30],
            "one two": [1, 2], "ten five": [10, 5], "twenty thirty": [20, 30], "5 minutes thirty seconds": [5, 30],
        })

    def test_russian(self):
        self.check(ru, {
            "": [], "двадцать пять": [25], "сто": [100], "сто двадцать": [120], "сто двадцать пять": [125],
            "сто пять": [105], "один час двадцать пять минут": [1, 25], "до нуля": [0], "50%": [50],
            "до пятидесяти": [50], "до сорока": [40], "до ста": [100], "от десяти до двадцати пяти": [10, 25],
            "с трёх": [3], "на двух": [2], "двести пятьдесят": [250], "1 час двадцать минут": [1, 20],
            "две тысячи двадцать шесть": [2026],
        })

    def test_duration_russian(self):
        for text, expected in (
            ("на двадцать пять минут", 1500), ("на пять", 300), ("на тридцать секунд", 30),
            ("на полчаса", 1800), ("на полминуты", 30), ("через полторы минуты", 90),
            ("через полтора часа", 5400), ("на два с половиной часа", 9000), ("на час с половиной", 5400),
            ("на четверть часа", 900), ("на минуту", 60), ("через час", 3600), ("на пару минут", 120),
            ("на час тридцать", 5400), ("1 час 20 минут", 4800), ("на ноль минут", 0), ("без чисел", 0),
        ):
            with self.subTest(text):
                self.assertEqual(ru.parse_duration(text), expected)

    def test_duration_english(self):
        for text, expected in (
            ("for twenty five minutes", 1500), ("one hour twenty five minutes", 5100),
            ("for half an hour", 1800), ("for an hour and a half", 5400), ("for one and a half minutes", 90),
            ("for a quarter of an hour", 900), ("for a minute", 60), ("in an hour", 3600),
            ("for a couple of minutes", 120), ("for 1.5 hours", 5400), ("for zero minutes", 0), ("plain text", 0),
        ):
            with self.subTest(text):
                self.assertEqual(en.parse_duration(text), expected)

    def test_ordinals(self):
        self.assertEqual(ru.find_ordinal("в половине восьмого"), 8)
        self.assertEqual(ru.find_ordinal("на третий рабочий стол"), 3)
        self.assertEqual(en.find_ordinal("third workspace"), 3)
        self.assertEqual(en.find_ordinal("21st"), 21)


class Stem(unittest.TestCase):
    def test_russian_endings(self):
        for forms in ("свободный свободной свободным свободную", "музыка музыку музыкой", "файл файлы файлов",
                      "запись записи записью", "тёплый теплый", "включи включить", "смена смену", "сила силу"):
            with self.subTest(forms):
                self.assertEqual(len({ru.stem(word) for word in forms.split()}), 1)

    def test_russian_other_words(self):
        for order, *others in (("выключи", "включи", "выключись", "выключен", "выключил"),
                               ("закрой", "открой", "закрыл", "закрыта", "закрыто")):
            for other in others:
                with self.subTest(other):
                    self.assertNotEqual(ru.stem(order), ru.stem(other))

    def test_english_is_left_alone(self):
        self.assertEqual(en.stem("windows"), "windows")


class PartOfDay(unittest.TestCase):
    def test_every_hour_has_one(self):
        for lang in (en, ru):
            for hour in range(24):
                with mock.patch.object(lang, "datetime") as clock:
                    clock.now.return_value = datetime(2026, 1, 1, hour, 30)
                    self.assertIsInstance(lang.get_part_of_day(), str, f"{lang.__name__} {hour}h")
                    if hour == 0:
                        self.assertIn(lang.get_part_of_day(), ("night", "доброй ночи"))


class Layout(unittest.TestCase):
    def test_russian_and_english_layouts(self):
        self.assertEqual(ru.other_layout("cnjg"), "стоп")
        self.assertEqual(ru.other_layout('~{}:"<>'), "ЁХЪЖЭБЮ")
        self.assertEqual(en.other_layout("ыещз"), "stop")
        self.assertEqual(en.other_layout("щзут еудупкфь"), "open telegram")
        self.assertEqual(en.other_layout("сдщыу цштвщц"), "close window")
