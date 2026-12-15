import unittest
from unittest import mock

from tests.helpers import api, assistant, manager, plugin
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
            ("два в десятой степени", 1024),
            ("три в четвертой степени", 81),
            ("5 в квадрате", 25),
            ("3,5 умножить на 2", 7),
            ("три с половиной плюс один", 4.5),
            ("два с четвертью умножить на четыре", 9),
            ("ноль целых пять десятых умножить на два", 1),
            ("ноль целых пять сотых умножить на сто", 5),
            ("одна целая двадцать пять сотых плюс два", 3.25),
            ("миллион разделить на четыре", 250000),
            ("два миллиона разделить на пять", 400000),
            ("миллиард разделить на тысячу", 1000000),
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
            ("two to the tenth power", 1024),
            ("three to the third power", 27),
            ("100 divided by 4", 25),
            ("3 point 5 times 2", 7),
            ("zero point five times two", 1),
            ("three and a half plus one", 4.5),
            ("two and a quarter times four", 9),
            ("one million divided by four", 250000),
            ("two million divided by five", 400000),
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

    def test_non_real_and_non_finite_do_not_raise(self):
        for lang, expr in (
            ("en", "(-1) ** 0.5"),
            ("en", "(-4) ** 0.5"),
            ("en", "square root of -9"),
            ("ru", "квадратный корень из минус 4"),
            ("en", "1e308 * 10"),
        ):
            with self.subTest(expr):
                self.assertIsNone(self.calc.evaluate_expression(expr, lang))
        with mock.patch.object(api, "say") as say:
            self.calc.calculate("(-1) ** 0.5")
            say.assert_called_once()

    def test_unit_conversions(self):
        for lang, expr, expected_val, expected_unit in (
            ("ru", "100 километров в мили", 62.1371, "mi"),
            ("ru", "десять килограмм в фунты", 22.0462, "lb"),
            ("ru", "три с половиной километра в метры", 3500.0, "m"),
            ("ru", "ноль градусов цельсия в фаренгейты", 32.0, "f"),
            ("ru", "минус 40 цельсия в фаренгейты", -40.0, "f"),
            ("ru", "100 километров в час в миль в час", 62.1371, "mph"),
            ("ru", "2 гигабайта в мегабайты", 2048.0, "mb"),
            ("en", "100 kilometers to miles", 62.1371, "mi"),
            ("en", "three and a half kilometers to meters", 3500.0, "m"),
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
            ("ru", ru, "посчитай два в десятой степени", "calculate"),
            ("ru", ru, "посчитай 10 разделить на 0", "calculate"),
            ("ru", ru, "конвертируй 100 километров в мили", "convert_units"),
            ("en", en, "calculate 15 percent of 240", "calculate"),
            ("en", en, "calculate 10 divided by 0", "calculate"),
            ("en", en, "convert 100 kilometers to miles", "convert_units"),
        ):
            with self.subTest(phrase):
                cmds = manager(lang)
                tokens, matches = cmds.match(phrase)
                self.assertTrue(cmds.understood(tokens, matches, helpers.is_quantity))
                self.assertEqual([m.command.action for m, _ in matches], [action])

        # Non-calc phrases, currencies, and unknown/incompatible units must NOT be understood.
        for lang, helpers, phrase in (
            ("ru", ru, "сколько будет стоить билет"),
            ("ru", ru, "переведи слово солнце на английский"),
            ("ru", ru, "посчитай сколько у меня уроков на этой неделе"),
            ("ru", ru, "посчитай расходы за месяц"),
            ("ru", ru, "вычисли сколько я потратил"),
            ("ru", ru, "посчитай 100 долларов в евро"),
            ("ru", ru, "конвертируй 50 евро в рубли"),
            ("ru", ru, "конвертируй 5 кг в километры"),
            ("ru", ru, "посчитай"),
            ("en", en, "how much is a ticket to berlin"),
            ("en", en, "calculate how many lessons i have this week"),
            ("en", en, "calculate my monthly expenses"),
            ("en", en, "compute how much i spent"),
            ("en", en, "convert 100 dollars to euros"),
            ("en", en, "convert 50 usd to eur"),
            ("en", en, "convert 5 pounds to miles"),
            ("en", en, "calculate"),
        ):
            with self.subTest(phrase):
                cmds = manager(lang)
                tokens, matches = cmds.match(phrase)
                self.assertFalse(cmds.understood(tokens, matches, helpers.is_quantity))

    def test_agent_gets_non_calculations_and_fallback_speaks_error(self):
        handler = mock.Mock(return_value=True)
        with mock.patch.object(api, "request_handlers", [handler]), \
                mock.patch.object(api, "say") as say, \
                mock.patch.object(assistant, "do") as do:
            assistant.handle("посчитай сколько у меня уроков на этой неделе")
            self.assertFalse(handler.call_args.kwargs["understood"])
            do.assert_not_called()
            say.assert_not_called()
            trace = api.conversations.messages[-1]["trace"]
            self.assertIn("уроков", trace["unaccounted"])

            handler.reset_mock()
            assistant.handle("посчитай 100 долларов в евро")
            self.assertFalse(handler.call_args.kwargs["understood"])
            do.assert_not_called()

            # Division by zero is understood and runs immediately without going to the agent.
            handler.reset_mock()
            handler.return_value = False
            assistant.handle("посчитай 10 разделить на 0")
            self.assertTrue(handler.call_args.kwargs["understood"])
            do.assert_called_once()

        # Without an agent taking the request, the spoken error still works.
        with mock.patch.object(api, "request_handlers", []), mock.patch.object(api, "say") as say:
            self.calc.calculate("сколько у меня уроков")
            self.assertIn("не получилось", say.call_args.args[0].lower())
            say.reset_mock()
            self.calc.convert_units("100 долларов в евро")
            self.assertIn("единицы", say.call_args.args[0].lower())

