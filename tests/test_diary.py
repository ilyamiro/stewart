import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from api.plugins import load_plugin
from tests.helpers import api, manager
from utils import tools
from utils.constants import DEFAULT_PLUGINS_DIR
from utils.lang import en, ru

diary = tools.load("diary")

with mock.patch.dict(api.config["plugins"], {"diary": {"enabled": True}}), mock.patch.object(api, "add_commands"), \
        mock.patch.object(api, "note_sources", []), mock.patch.dict(api.actions):
    load_plugin(api, DEFAULT_PLUGINS_DIR / "diary")
actions = sys.modules["plugins.diary.actions"]

DAY = date(2026, 12, 7)
TEMPLATE = """---
title: "<% `${tp.date.now('DD.MM.YYYY')}` %>"
date: <% tp.date.now("YYYY-MM-DD") %>
tags:
  - year/<% tp.date.now("YYYY") %>
---

<%*
const filename = tp.date.now("DD.MM.YYYY");
if (tp.file.title !== filename) {
  await tp.file.rename(filename);
}
-%>
<% tp.file.cursor() %>
"""


class Vault(unittest.TestCase):
    def setUp(self):
        self.vault = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.vault)
        (self.vault / ".obsidian").mkdir()
        (self.vault / "Templates").mkdir()
        (self.vault / diary.TEMPLATE).write_text(TEMPLATE)
        patch = mock.patch.object(diary, "VAULT", self.vault)
        patch.start()
        self.addCleanup(patch.stop)

    def entry(self, day=DAY):
        return diary.path(day).read_text()


class Entry(Vault):
    def test_made_from_the_template_as_templater_does(self):
        self.assertEqual(diary.add("", DAY), (self.vault / "Diary/2026/07.12.2026.md", True))
        self.assertEqual(self.entry(), '---\ntitle: "07.12.2026"\ndate: 2026-12-07\ntags:\n  - year/2026\n---\n\n\n')

    def test_the_text_goes_where_the_cursor_is(self):
        diary.add("Today was good.", DAY)
        self.assertTrue(self.entry().endswith("---\n\nToday was good.\n"))

    def test_more_is_a_paragraph_of_the_entry(self):
        diary.add("one", DAY)
        self.assertEqual(diary.add("two", DAY)[1], False)
        diary.add("  three \n", DAY)
        self.assertTrue(self.entry().endswith("---\n\none\n\ntwo\n\nthree\n"))

    def test_an_empty_entry_is_filled_not_followed(self):
        diary.add("", DAY)
        diary.add("one", DAY)
        self.assertTrue(self.entry().endswith("---\n\none\n"))

    def test_nothing_added_leaves_the_entry(self):
        diary.add("one", DAY)
        before = self.entry()
        diary.add("  ", DAY)
        self.assertEqual(self.entry(), before)

    def test_a_year_has_its_own_folder_and_tag(self):
        file, _ = diary.add("new year", date(2027, 1, 3))
        self.assertEqual(file, self.vault / "Diary/2027/03.01.2027.md")
        self.assertIn("year/2027", file.read_text())

    def test_no_file_is_left_beside_it(self):
        diary.add("one", DAY)
        diary.add("two", DAY)
        self.assertEqual([p.name for p in (self.vault / "Diary/2026").iterdir()], ["07.12.2026.md"])

    def test_no_vault(self):
        with mock.patch.object(diary, "VAULT", self.vault / "elsewhere"), self.assertRaises(OSError):
            diary.add("one", DAY)

    def test_what_only_obsidian_fills_in_is_refused(self):
        for tag in ("<% tp.file.title %>", '<% tp.date.now("dddd") %>'):
            with self.subTest(tag):
                (self.vault / diary.TEMPLATE).write_text(TEMPLATE + tag)
                with self.assertRaises(ValueError):
                    diary.add("one", DAY)
        self.assertFalse(diary.path(DAY).exists())


class Command(Vault):
    def cli(self, *arguments):
        with mock.patch.object(diary, "open_in_obsidian") as opened:
            return diary.run(list(arguments)), opened

    def test_add(self):
        result, opened = self.cli("add", "--day", "2026-12-07", "It's fine.")
        self.assertEqual(result, {"entry": "Diary/2026/07.12.2026.md", "made_now": True})
        self.assertTrue(self.entry().endswith("\n\nIt's fine.\n"))
        opened.assert_not_called()

    def test_open_makes_the_entry_and_opens_it(self):
        result, opened = self.cli("open", "--day", "2026-12-07")
        self.assertTrue(result["made_now"])
        opened.assert_called_once_with(diary.path(DAY))
        self.assertFalse(self.cli("open", "--day", "2026-12-07")[0]["made_now"])

    def test_usage(self):
        for arguments in ((), ("add",), ("add", " "), ("add", "a", "b"), ("open", "x"), ("remove", "1")):
            with self.subTest(arguments), self.assertRaises(ValueError):
                self.cli(*arguments)

    def test_opened_by_its_path(self):
        with mock.patch("subprocess.Popen") as popen:
            diary.open_in_obsidian(Path("/v/Diary/2026/07.12.2026.md"))
        self.assertEqual(popen.call_args.args[0], ["xdg-open", "obsidian://open?path=/v/Diary/2026/07.12.2026.md"])


class Phrases(unittest.TestCase):
    def understood(self, lang, helpers, phrase):
        commands = manager(lang)
        tokens, matches = commands.match(phrase)
        if commands.understood(tokens, matches, helpers.is_quantity):
            return [(match.command.action, context) for match, context in matches]

    def test_dictated(self):
        for lang, helpers, phrase, text in (
                ("ru", ru, "запиши в дневник сегодня был хороший день", "сегодня был хороший день"),
                ("ru", ru, "добавь в дневник что я ходил в зал", "что я ходил в зал"),
                ("ru", ru, "в дневник запиши я устал", "я устал"),
                ("ru", ru, "напиши в дневнике сегодня я встретил риту", "сегодня я встретил риту"),
                ("ru", ru, "дорогой дневник сегодня было тяжело", "сегодня было тяжело"),
                ("en", en, "write in my diary today was a good day", "today was a good day"),
                ("en", en, "add to diary that i went to the gym", "i went to the gym"),
                ("en", en, "in my diary write i feel great", "i feel great"),
                ("en", en, "dear diary today i met rita", "today i met rita"),
                ("en", en, "put in the journal i finished the essay", "i finished the essay")):
            with self.subTest(phrase):
                self.assertEqual(self.understood(lang, helpers, phrase), [("write_diary", text)])

    def test_what_it_points_at_is_left_to_the_agent(self):
        for phrase in ("добавь это в дневник", "запиши эту мысль в дневник", "занеси его в дневник"):
            with self.subTest(phrase):
                self.assertIsNone(self.understood("ru", ru, phrase))

    def test_made_and_opened(self):
        for lang, helpers, phrases in (
                ("ru", ru, ("открой дневник", "открой мой дневник", "новая запись в дневнике", "создай запись в дневнике",
                            "создай новую запись в дневнике", "сделай запись в дневнике")),
                ("en", en, ("open diary", "open my diary", "new diary entry", "make a new diary entry",
                            "create diary entry", "show me the diary"))):
            for phrase in phrases:
                with self.subTest(phrase):
                    self.assertEqual(self.understood(lang, helpers, phrase), [("open_diary", "")])

    def test_what_is_more_than_opening_is_left_to_the_agent(self):
        self.assertIsNone(self.understood("ru", ru, "открой дневник и расскажи анекдот"))
        self.assertIsNone(self.understood("en", en, "open diary and tell me a joke"))


class Actions(Vault):
    def act(self, action, **kwargs):
        with mock.patch.object(api, "say") as say, mock.patch.object(api, "show") as show, \
                mock.patch.object(diary, "open_in_obsidian") as opened, \
                mock.patch.object(actions.app.locales, "translate", lambda plugin, key: key):
            action(**kwargs)
        return say, show, opened

    def test_written(self):
        with mock.patch.object(diary, "date", SimpleNamespace(today=lambda: DAY)):
            say, show, _ = self.act(actions.write_diary, context="I feel great")
        say.assert_called_once_with("written")
        show.assert_called_once_with(detail="07.12.2026")
        self.assertIn("I feel great", self.entry())

    def test_the_text_must_be_something(self):
        validator = api.manager._validators["diary.write_diary"]
        self.assertFalse(validator(context=" "))
        self.assertTrue(validator(context="a day"))

    def test_opened(self):
        with mock.patch.object(diary, "date", SimpleNamespace(today=lambda: DAY)):
            say, _, opened = self.act(actions.open_diary)
            self.assertEqual(say.call_args.args, ("opened.new",))
            opened.assert_called_once_with(diary.path(DAY))
            self.assertEqual(self.act(actions.open_diary)[0].call_args.args, ("opened.today",))

    def test_unreachable_diary_is_said(self):
        with mock.patch.object(diary, "VAULT", self.vault / "elsewhere"):
            say, show, _ = self.act(actions.write_diary, context="one")
        say.assert_called_once_with("failed")
        show.assert_not_called()


class Agent(Vault):
    def test_told_how_when_the_diary_is_spoken_of(self):
        for request in ("запиши в дневнике что я устал", "что я писал в дневнике вчера", "put this in my diary",
                        "I want to write in my journal"):
            with self.subTest(request):
                notes = actions.notes(request)
                self.assertIn("stewart --diary add", notes)
                self.assertIn("not made yet", notes)

    def test_not_otherwise(self):
        self.assertEqual(actions.notes("сделай громче"), "")
        self.assertEqual(actions.notes("how many calories"), "")

    def test_knows_the_entry_is_made(self):
        diary.add("one")
        self.assertIn("Today's entry: made", actions.notes("open my diary"))
        self.assertNotIn("one", actions.notes("open my diary").split("Today's entry")[1])
