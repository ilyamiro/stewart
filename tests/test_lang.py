"""The language helpers: numbers, durations and phrasing in Russian and English."""
import unittest
from datetime import datetime
from unittest import mock

import tests.helpers  # noqa: F401  (loads the app first)
from app import greeting
from utils.constants import DEFAULT_CONFIG_DIR
from utils.lang import en, ru
from utils.system import load_yaml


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
        self.assertEqual([greeting.part_of_day(hour) for hour in (0, 3, 4, 12, 13, 16, 17, 23)],
                         ["night", "night", "morning", "morning", "afternoon", "afternoon", "evening", "evening"])
        for lang in ("en", "ru"):
            answers = load_yaml(str(DEFAULT_CONFIG_DIR / f"langs/{lang}.yaml"))["answers"]
            self.assertEqual(set(answers["part_of_day"]), {"night", "morning", "afternoon", "evening"})


class Greeting(unittest.TestCase):
    """Only the start-up greeting fills in [get_part_of_day] and [get_weather_description]."""

    answers = {"part_of_day": {"night": "доброй ночи", "morning": "доброе утро", "afternoon": "добрый день",
                               "evening": "добрый вечер"},
               "weather_today": {"snow": ["Идет снег, сэр."], "unknown": ["Не знаю, сэр."]}}

    def test_templates_are_filled_in(self):
        with mock.patch.object(greeting, "datetime") as clock, \
                mock.patch.object(greeting, "fetch_weather", return_value={"condition": "snow"}):
            clock.now.return_value = datetime(2026, 1, 1, 9, 30)
            self.assertEqual(greeting.expand("[get_part_of_day], сэр", self.answers), "доброе утро, сэр")
            self.assertEqual(greeting.expand("[get_weather_description]. Чем помочь?", self.answers),
                             "Идет снег, сэр.. Чем помочь?")
        with mock.patch.object(greeting, "fetch_weather", return_value=None):
            self.assertEqual(greeting.expand("[get_weather_description]", self.answers), "Не знаю, сэр.")

    def test_what_else_is_said_is_said_as_it_is(self):
        from api.speech import tidy
        for text in ("See [normalize](https://example.com)", "Use [stem] here", "[get_weather_description]"):
            self.assertEqual(tidy(text), text)
        self.assertEqual(tidy("Идет снег, сэр.. Чем  помочь?"), "Идет снег, сэр. Чем помочь?")


class Layout(unittest.TestCase):
    def test_russian_and_english_layouts(self):
        self.assertEqual(ru.other_layout("cnjg"), "стоп")
        self.assertEqual(ru.other_layout('~{}:"<>'), "ЁХЪЖЭБЮ")
        self.assertEqual(en.other_layout("ыещз"), "stop")
        self.assertEqual(en.other_layout("щзут еудупкфь"), "open telegram")
        self.assertEqual(en.other_layout("сдщыу цштвщц"), "close window")
