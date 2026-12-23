"""The agent's models."""
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.helpers import api, manager
from tests.test_antigravity import load_antigravity
from utils import tools
from utils.lang import en, ru

models = tools.load("model")

LADDER = ["hydrogen", "neon", "carbon"]


def listed(*names):
    return [{"value": f"gemini-4-{name}-{level}", "title": f"Gemini 4 {name.capitalize()} ({level.capitalize()})"}
            for name, levels in names for level in levels]


MODELS = [*listed(("neon", ["high", "xhigh", "medium", "low"]), ("carbon", ["medium", "high", "low"]),
                  ("hydrogen", ["high", "xhigh", "medium", "low"])),
          {"value": "orchestrator", "title": "Orchestrator (Carbon)"}]


class Choose(unittest.TestCase):
    def chosen(self, current, name=None, level=None):
        found = models.choose(MODELS, current, LADDER, name, level)
        return found and found["value"].removeprefix("gemini-4-")

    def test_models(self):
        for current, wanted, expected in (
                ("gemini-4-hydrogen-low", {"name": "neon"}, "neon-low"),
                ("gemini-4-hydrogen-low", {"level": "high"}, "hydrogen-high"),
                ("gemini-4-hydrogen-high", {"name": "smarter"}, "neon-high"),
                ("gemini-4-neon-xhigh", {"name": "smarter"}, "carbon-high"),  # the nearest level it has
                ("gemini-4-carbon-low", {"name": "smarter"}, "carbon-low"),
                ("gemini-4-neon-low", {"name": "faster", "level": "high"}, "hydrogen-high"),
                ("gemini-4-neon-low", {"level": "higher"}, "neon-medium"),
                ("gemini-4-neon-low", {"level": "lower"}, "neon-low"),
                ("gemini-4-neon-low", {"level": "max"}, "neon-xhigh"),
                ("gemini-4-neon-low", {"name": "orchestrator"}, "orchestrator"),
                ("gemini-4-neon-low", {"name": "unheard of"}, None),
                ("orchestrator", {"name": "neon"}, "neon-medium"),
                ("orchestrator", {"name": "smarter"}, None),
                ("gone", {"level": "high"}, None)):
            with self.subTest(current=current, **wanted):
                self.assertEqual(self.chosen(current, **wanted), expected)

    def test_overview(self):
        self.assertIn("Gemini 4 Neon (low, medium, high, xhigh); Gemini 4 Carbon (low, medium, high)",
                      models.overview(MODELS))
        self.assertIn("Orchestrator (Carbon)", models.overview(MODELS))


class Phrases(unittest.TestCase):
    def setUp(self):
        self.actions, _ = load_antigravity()

    def understood(self, lang, helpers, phrase):
        commands = manager(lang)
        with mock.patch.object(api, "lang_utils", helpers):
            tokens, matches = commands.match(phrase)
            if not commands.understood(tokens, matches, helpers.is_quantity):
                return None
            return [(match.command.parameters.get("model"),
                     helpers.find_effort(context or (phrase if len(matches) == 1 else "")) or match.command.parameters.get("level"))
                    for match, context in matches if match.command.action in ("agent_model", "agent_effort")]

    def test_switching(self):
        for phrase, expected in (
                ("переключись на неон", ("neon", None)), ("переключи модель на гидроген", ("hydrogen", None)),
                ("а можешь переключиться на неон", ("neon", None)), ("поставь неон", ("neon", None)),
                ("переключись на неон на хай", ("neon", "high")), ("переключись на хайдроген лоу", ("hydrogen", "low")),
                ("переключись на модель поумнее", ("smarter", None)), ("переключись на более умную модель", ("smarter", None)),
                ("поменяй модель на более умную", ("smarter", None)), ("стань умнее", ("smarter", None)),
                ("переключись на модель побыстрее", ("faster", None)),
                ("слушай переключи свой эффорт на хай", (None, "high")), ("поставь усилие на высокое", (None, "high")),
                ("поставь effort на максимум", (None, "max")), ("эффорт экстра хай", (None, "xhigh")),
                ("думай побольше", (None, "higher")), ("подними эффорт", (None, "higher")),
                ("подними эффорт до среднего", (None, "medium")), ("снизь усилие", (None, "lower"))):
            with self.subTest(phrase):
                self.assertEqual(self.understood("ru", ru, phrase), [expected])
        for phrase, expected in (
                ("hey can you switch your effort to high", (None, "high")), ("can you switch to a smarter model", ("smarter", None)),
                ("just switch to neon", ("neon", None)), ("switch to neon high", ("neon", "high")),
                ("use hydrogen on low", ("hydrogen", "low")), ("switch to a faster model", ("faster", None)),
                ("think harder", (None, "higher")), ("set effort to extra high", (None, "xhigh")),
                ("lower your effort", (None, "lower"))):
            with self.subTest(phrase):
                self.assertEqual(self.understood("en", en, phrase), [expected])

    def test_two_at_once(self):
        self.assertEqual(self.understood("ru", ru, "переключись на неон и поставь эффорт на высокий"),
                         [("neon", None), (None, "high")])

    def test_left_to_the_agent(self):
        for lang, helpers, phrase in (
                ("ru", ru, "переключи эффорт"), ("ru", ru, "какая у тебя модель"), ("ru", ru, "думай про физику"),
                ("ru", ru, "не переключайся на неон"), ("ru", ru, "поставь неон на рабочий стол"),
                ("en", en, "switch effort"), ("en", en, "what do you think"), ("en", en, "use neon colours in the logo")):
            with self.subTest(phrase):
                self.assertIsNone(self.understood(lang, helpers, phrase))


class Switching(unittest.TestCase):
    def setUp(self):
        self.actions, _ = load_antigravity()
        self.settings = {**self.actions.settings, "model": "gemini-4-hydrogen-low", "ladder": LADDER}

        def change(key, value):
            self.settings["model"] = value

        self.change = mock.Mock(side_effect=change)
        for patcher in (mock.patch.object(self.actions, "settings", self.settings),
                        mock.patch.object(api.runtime, "read", lambda key, default=None: MODELS),
                        mock.patch.object(api, "change_setting", self.change)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_action(self, action, context="", **parameters):
        self.result = action(command=SimpleNamespace(parameters=parameters), context=context)
        return self.settings["model"]

    def test_model_then_effort(self):
        self.assertEqual(self.run_action(self.actions.agent_model, model="neon"), "gemini-4-neon-low")
        self.assertEqual(self.run_action(self.actions.agent_effort, "на высокий" if api.lang == "ru" else "high"),
                         "gemini-4-neon-high")
        self.assertEqual(self.run_action(self.actions.agent_effort, level="lower"), "gemini-4-neon-medium")

    def test_nothing_to_change(self):
        self.run_action(self.actions.agent_model, model="faster")
        self.change.assert_not_called()
        self.assertIn(api.locales.translate("antigravity", "names.hydrogen"), self.result.say)

    def test_the_agent_is_told_how(self):
        for request in ("открой файлы про физику", "i think there is something wrong with the wifi"):
            self.assertEqual(self.actions.about_model(request), "")
        for request in ("какая у тебя модель", "are you able to think harder about this"):
            self.assertIn("You run on Gemini 4 Hydrogen (Low)", self.actions.about_model(request))


class CommandLine(unittest.TestCase):
    """`stewart --model`, against a stand-in for the running Stewart."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "stewart.sock"
        patcher = mock.patch.dict("os.environ", STEWART_SOCKET=str(path))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.values = {models.KEY: "gemini-4-hydrogen-low", models.LADDER: LADDER}
        self.listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.listener.close)
        self.listener.bind(str(path))

    def serve(self):
        self.listener.listen()

        def answer():
            connection, _ = self.listener.accept()
            with connection, connection.makefile("rw", encoding="utf-8") as lines:
                for message in ({"type": "status", "models": MODELS}, {"type": "chats"}):
                    print(json.dumps(message), file=lines, flush=True)
                for line in lines:
                    message = json.loads(line)
                    if message["type"] == "set":
                        self.values[message["key"]] = message["value"]
                    print(json.dumps({"type": "settings", "values": self.values, "error": ""}), file=lines, flush=True)
        threading.Thread(target=answer, daemon=True).start()

    def test_switches(self):
        for words, expected in (("neon high", "gemini-4-neon-high"), ("smarter", "gemini-4-carbon-high"),
                                ("gemini-4-neon-low", "gemini-4-neon-low"), ("HIGHER", "gemini-4-neon-medium")):
            with self.subTest(words):
                self.serve()
                self.assertIn("Switched from", models.run(words.split()))
                self.assertEqual(self.values[models.KEY], expected)

    def test_shows_and_refuses(self):
        self.serve()
        self.assertIn("Now: Gemini 4 Hydrogen (Low)", models.run([]))
        self.serve()
        with self.assertRaisesRegex(ValueError, "no such model"):
            models.run(["unheard"])

    def test_not_running(self):
        with self.assertRaisesRegex(ValueError, "not running"):
            models.run(["neon"])
