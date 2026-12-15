import unittest
from unittest import mock

from tests.helpers import api, manager, plugin
from utils.lang import en, ru


class Calc(unittest.TestCase):
    def setUp(self):
        self.calc = plugin("calc.actions")

    def test_arithmetic_russian(self):
        for expr, expected in (
            ("два плюс два", 4),
            ("двадцать пять умножить на четыре", 100),
            ("два на два", 4),
            ("100 разделить на 4", 25),
            ("15 процентов от 240", 36),
            ("квадратный корень из 144", 12),
            ("2 в степени 10", 1024),
            ("5 в квадрате", 25),
            ("3,5 умножить на 2", 7),
            ("2 + 2 * 2", 6),
        ):
            with self.subTest(expr):
                self.assertAlmostEqual(self.calc.evaluate_expression(expr, "ru"), expected, places=4)

    def test_arithmetic_english(self):
        for expr, expected in (
            ("twenty five times four", 100),
            ("15 percent of 240", 36),
            ("square root of 144", 12),
            ("2 to the power of 10", 1024),
            ("100 divided by 4", 25),
            ("3 point 5 times 2", 7),
            ("(2 + 3) * 4", 20),
        ):
            with self.subTest(expr):
                self.assertAlmostEqual(self.calc.evaluate_expression(expr, "en"), expected, places=4)

    def test_arithmetic_errors(self):
        with self.assertRaises(ZeroDivisionError):
            self.calc.evaluate_expression("10 / 0", "en")
        with self.assertRaises(ValueError):
            self.calc.evaluate_expression("2 ** 5000", "en")
        self.assertIsNone(self.calc.evaluate_expression("стоимость билета", "ru"))
        self.assertIsNone(self.calc.evaluate_expression("__import__('os').system('ls')", "en"))

    def test_unit_conversions(self):
        for lang, expr, expected_val, expected_unit in (
            ("ru", "100 километров в мили", 62.1371, "mi"),
            ("ru", "десять килограмм в фунты", 22.0462, "lb"),
            ("ru", "ноль градусов цельсия в фаренгейты", 32.0, "f"),
            ("ru", "минус 40 цельсия в фаренгейты", -40.0, "f"),
            ("ru", "100 километров в час в миль в час", 62.1371, "mph"),
            ("ru", "2 гигабайта в мегабайты", 2048.0, "mb"),
            ("en", "100 kilometers to miles", 62.1371, "mi"),
            ("en", "70 fahrenheit in celsius", 21.1111, "c"),
            ("en", "2 in to cm", 5.08, "cm"),
            ("en", "5 pounds to kilograms", 2.2680, "kg"),
            ("en", "1 gallon to liters", 3.7854, "l"),
        ):
            with self.subTest(expr):
                val, unit = self.calc.convert_value(expr, lang)
                self.assertEqual(unit, expected_unit)
                self.assertAlmostEqual(val, expected_val, places=2)

    def test_unit_conversion_errors(self):
        self.assertEqual(self.calc.convert_value("5 кг в километры", "ru"), "incompatible")
        self.assertEqual(self.calc.convert_value("5 pounds to miles", "en"), "incompatible")
        self.assertEqual(self.calc.convert_value("просто текст", "ru"), "unknown_units")

    def test_actions_and_matching(self):
        with mock.patch.object(api, "say") as say:
            self.calc.calculate("25 умножить на 4")
            self.assertIn("сто", say.call_args.args[0].lower())
            say.reset_mock()
            self.calc.calculate("10 / 0")
            self.assertIn("ноль", say.call_args.args[0].lower())
            say.reset_mock()
            self.calc.convert_units("2 гигабайта в мегабайты")
            self.assertIn("мегабайт", say.call_args.args[0].lower())

        for lang, helpers, phrase, action in (
            ("ru", ru, "посчитай 25 умножить на 4", "calculate"),
            ("ru", ru, "конвертируй 100 километров в мили", "convert_units"),
            ("en", en, "calculate 15 percent of 240", "calculate"),
            ("en", en, "convert 100 kilometers to miles", "convert_units"),
        ):
            with self.subTest(phrase):
                cmds = manager(lang)
                tokens, matches = cmds.match(phrase)
                self.assertTrue(cmds.understood(tokens, matches, helpers.is_quantity))
                self.assertEqual([m.command.action for m, _ in matches], [action])

        # Non-calc phrases must not be swallowed.
        for lang, helpers, phrase in (
            ("ru", ru, "сколько будет стоить билет"),
            ("ru", ru, "переведи слово солнце на английский"),
            ("en", en, "how much is a ticket to berlin"),
        ):
            with self.subTest(phrase):
                cmds = manager(lang)
                self.assertFalse(cmds.understood(*cmds.match(phrase), helpers.is_quantity))
