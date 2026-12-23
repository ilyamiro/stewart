"""The settings the desktop app shows and changes."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from tests.helpers import api, assistant, manager  # noqa: F401  (the environment has to be set up first)
from utils import autostart, config, settings
from utils.constants import DEFAULT_CONFIG_DIR, DEFAULT_PLUGINS_DIR
from utils.system import load_yaml

CONFIG = """# mine
audio:
  tts:
    speed: 1.0   # not too fast
settings: {react-no-command: true}
"""


class UserFiles(unittest.TestCase):
    """With a configuration directory of its own."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.file = self.directory / "config.yaml"
        self.file.write_text(CONFIG)
        for module in (config, settings):
            patcher = mock.patch.object(module, "USER_CONFIG_DIR", self.directory)
            patcher.start()
            self.addCleanup(patcher.stop)

    def value(self, key):
        return settings.describe()["values"][key]


class Described(UserFiles):
    def test_every_bundled_setting_is_shown(self):
        def keys(node, path=""):
            for key, value in node.items():
                yield from keys(value, f"{path}{key}.") if isinstance(value, dict) else [f"{path}{key}"]

        with mock.patch.dict("os.environ", STEWART_LANG="ru"):
            shown = set(settings.describe()["values"])
        with mock.patch.dict("os.environ", STEWART_LANG="en"):
            shown |= set(settings.describe()["values"])
        configured = set(keys(load_yaml(str(DEFAULT_CONFIG_DIR / "config.yaml"))))
        # An old name of `backend`, the language's other name, and the part of the voice that Russian does not have.
        self.assertEqual(configured - shown, set())
        for path in DEFAULT_PLUGINS_DIR.glob("*/manifest.yaml"):
            manifest = load_yaml(str(path))
            self.assertTrue(manifest["title"] and manifest["description"])
            for key in manifest.get("settings") or {}:
                self.assertIn(f"plugins.{manifest['name']}.{key}", shown)
                self.assertIn("title", manifest["fields"][key])

    def test_defaults_are_accepted(self):
        for lang in ("ru", "en"):
            with mock.patch.dict("os.environ", STEWART_LANG=lang):
                described = settings.describe()
            known = set(described["values"])
            for field in settings._all_fields(described["pages"], described["plugins"]):
                if field["key"] in described["defaults"]:
                    settings._checked(field, described["defaults"][field["key"]])
                for condition in field["when"]:
                    self.assertIn(condition["key"], known)

    def test_every_command_is_listed(self):
        listed = {tuple(phrase.split()) for command in settings.describe()["commands"] for phrase in command["phrases"]}
        for command in manager("ru").commands:  # those with a link say it after the phrase
            self.assertTrue(any(tuple(command.keywords[:length]) in listed
                                for length in range(1, len(command.keywords) + 1)), command.keywords)

    def test_own_command(self):
        (self.directory / "commands").mkdir()
        (self.directory / "commands/ru.yaml").write_text("web: {mine: {phrases: [моё], action: browser}, broken: {phrases: [а]}}")
        keys = [command["key"] for command in settings.describe()["commands"]]
        self.assertIn("commands.web.mine", keys)
        self.assertNotIn("commands.web.broken", keys)


class Changed(UserFiles):
    def test_rest_of_the_file_is_kept(self):
        settings.change("audio.tts.speed", 1.25)
        settings.change("plugins.antigravity.enabled", True)
        self.assertEqual(self.file.read_text(), CONFIG.replace("1.0 ", "1.25")
                         + "plugins:\n  antigravity:\n    enabled: true\n")
        self.assertEqual((self.value("audio.tts.speed"), self.value("plugins.antigravity.enabled")), (1.25, True))

    def test_without_a_file(self):
        self.file.unlink()
        settings.change("settings.trigger.trigger-mode", "timed")
        self.assertEqual(load_yaml(str(self.file)), {"settings": {"trigger": {"trigger-mode": "timed"}}})
        self.file.write_text("# nothing yet\n")
        settings.change("settings.trigger.trigger-time", 45)
        self.assertEqual(self.file.read_text(), "# nothing yet\nsettings:\n  trigger:\n    trigger-time: 45\n")

    def test_words_yaml_takes_for_something_else(self):
        words = ["on", "yes", "1", "null", "a: b", "# c", "да"]
        settings.change("specifications.ru.triggers", words)
        self.assertEqual(self.value("specifications.ru.triggers"), words)
        self.assertEqual(config.load_config("ru")["settings"]["trigger"]["triggers"], words)

    def test_refused(self):
        for key, value in (("audio.tts.speed", 9), ("audio.tts.speed", "1"), ("audio.tts.speed", True),
                           ("audio.tts.ru.m", "nobody"), ("audio.tts.enable", 1), ("nothing", 1), ("lang.prefix", "../x"),
                           ("specifications.ru.triggers", "on"), ("commands.core.stop.action", ["x"]),
                           ("commands.core.nothing.phrases", ["x"]), ("commands.core.stop.synonyms", ["стоп"])):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                settings.change(key, value)
        self.assertEqual(self.file.read_text(), CONFIG)
        self.assertEqual([path.name for path in self.directory.iterdir()], ["config.yaml"])

    def test_broken_file(self):
        self.file.write_text("a: [")
        described = settings.respond({"type": "set", "key": "audio.tts.speed", "value": 1.5})
        self.assertIn("cannot be read", described["error"])
        self.assertEqual(self.file.read_text(), "a: [")

    def test_command(self):
        settings.change("commands.core.stop.phrases", ["  Хватит  Уже ", "", "хватит уже"])
        settings.change("commands.core.stop.synonyms", ["хватит: Довольно, всё"])
        self.assertEqual(yaml.safe_load((self.directory / "commands/ru.yaml").read_text()),
                         {"core": {"stop": {"phrases": ["хватит уже"], "synonyms": {"хватит": ["довольно", "всё"]}}}})
        self.assertEqual(self.value("commands.core.stop.synonyms"), ["хватит: довольно, всё"])

    def test_language(self):
        with mock.patch.dict("os.environ"):
            del settings.os.environ["STEWART_LANG"]
            settings.change("lang.prefix", "en")
            described = settings.describe()
        self.assertEqual(load_yaml(str(self.file))["lang"], {"prefix": "en"})
        self.assertEqual(described["values"]["lang.prefix"], "en")
        self.assertIn("audio.tts.en.m", described["values"])

    def test_language_is_kept_in_one_place(self):
        with mock.patch.dict("os.environ"), mock.patch.object(config.sys, "argv", ["stewart"]):
            del settings.os.environ["STEWART_LANG"]
            self.assertEqual(config.load_lang(), "ru")  # the bundled one
            settings.set_lang("english")
            self.assertEqual(config.load_lang(), "en")
            settings.os.environ["STEWART_LANG"] = "russian"
            self.assertEqual(config.load_lang(), "ru")
        with self.assertRaises(ValueError):
            settings.set_lang("deutsch")
        self.assertIn("# not too fast", self.file.read_text())

    def test_lang_txt_is_moved_into_config_yaml(self):
        """lang.txt, where the language was kept until December 2026, came before config.yaml."""
        self.file.write_text("lang: {prefix: en}\n")
        (self.directory / "lang.txt").write_text("ru\n")
        with mock.patch.dict("os.environ"), mock.patch.object(config.sys, "argv", ["stewart"]):
            del settings.os.environ["STEWART_LANG"]
            self.assertEqual(config.load_lang(), "ru")
            self.assertFalse((self.directory / "lang.txt").exists())
            self.assertEqual(load_yaml(str(self.file))["lang"], {"prefix": "ru"})
            (self.directory / "lang.txt").write_text("deutsch\n")  # not one of Stewart's: kept, and not followed
            with self.assertLogs("config", "ERROR"):
                self.assertEqual(config.load_lang(), "ru")
            self.assertEqual((self.directory / "lang.txt").read_text(), "deutsch\n")

    def test_link_stays_a_link(self):
        target = self.directory / "dotfiles.yaml"
        self.file.rename(target)
        self.file.symlink_to(target)
        settings.change("audio.tts.speed", 1.5)
        self.assertTrue(self.file.is_symlink())
        self.assertIn("1.5", target.read_text())



class AtLogin(UserFiles):
    """The setting that is the state of a systemd service."""

    def setUp(self):
        super().setUp()
        self.units = self.directory / "systemd"
        self.link = self.units / "graphical-session.target.wants/stewart.service"
        for patcher in (mock.patch.object(autostart, "UNITS", self.units),
                        mock.patch("shutil.which", lambda name, path=None: "/apps/100% mine/stewart" if path else "/nix/store/x/bin/stewart"),
                        mock.patch.dict("os.environ", PATH="/nix/store/x/bin:/usr/bin:/home/me/.local/bin")):
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("subprocess.run", side_effect=self.systemctl)
        self.run_ = patcher.start()
        self.addCleanup(patcher.stop)

    def systemctl(self, command, **kwargs):
        if command[2] == "enable":
            self.link.parent.mkdir()
            self.link.symlink_to(self.units / "stewart.service")
        else:
            self.link.unlink()

    def test_turned_on_and_off(self):
        self.assertIs(self.value(settings.AT_LOGIN), False)
        self.assertIs(settings.respond({"type": "set", "key": settings.AT_LOGIN, "value": True})["values"][settings.AT_LOGIN], True)
        unit = (self.units / "stewart.service").read_text()
        self.assertIn('ExecStart="/apps/100%% mine/stewart"\n', unit)
        self.assertIn('Environment="PATH=/usr/bin:/home/me/.local/bin"\n', unit)
        settings.change(settings.AT_LOGIN, True)  # it is already
        settings.change(settings.AT_LOGIN, False)
        self.assertIs(self.value(settings.AT_LOGIN), False)
        self.assertEqual([call.args[0][2] for call in self.run_.call_args_list], ["enable", "disable"])
        self.assertEqual(self.file.read_text(), CONFIG)

    def test_without_systemd(self):
        self.run_.side_effect = FileNotFoundError("systemctl")
        described = settings.respond({"type": "set", "key": settings.AT_LOGIN, "value": True})
        self.assertIn("systemctl", described["error"])
        self.assertIs(described["values"][settings.AT_LOGIN], False)


if __name__ == "__main__":
    unittest.main()
