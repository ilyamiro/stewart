"""The life plugin: mail, Telegram, calendar and school through the user's hub."""
import json
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from api.plugins import load_plugin
from tests.helpers import api, manager
from utils.constants import DEFAULT_PLUGINS_DIR
from utils.lang import en, ru

with mock.patch.dict(api.config["plugins"], {"life": {"enabled": True}}), mock.patch.object(api, "add_commands"), \
        mock.patch.object(api, "note_sources", []), mock.patch.dict(api.actions):
    load_plugin(api, DEFAULT_PLUGINS_DIR / "life")
actions = sys.modules["plugins.life.actions"]
client = sys.modules["plugins.life.client"]


class Phrases(unittest.TestCase):
    def understood(self, lang, helpers, phrase):
        commands = manager(lang)
        tokens, matches = commands.match(phrase)
        if commands.understood(tokens, matches, helpers.is_quantity):
            return [(match.command.action, *match.command.parameters.values()) for match, _ in matches]

    def test_answered_without_the_agent(self):
        for lang, helpers, phrase, expected in (
                ("ru", ru, "сколько у меня новых писем", ("unread_mail",)),
                ("ru", ru, "есть ли у меня новые письма", ("unread_mail",)),
                ("ru", ru, "кто мне написал", ("unread_messages",)),
                ("ru", ru, "какие у меня завтра уроки", ("lessons", "tomorrow")),
                ("ru", ru, "что у меня в календаре на сегодня", ("events", "today")),
                ("en", en, "how many new emails do i have", ("unread_mail",)),
                ("en", en, "what classes do i have tomorrow", ("lessons", "tomorrow")),
                ("en", en, "what is on my calendar today", ("events", "today"))):
            with self.subTest(phrase):
                self.assertEqual(self.understood(lang, helpers, phrase), [expected])

    def test_left_to_the_agent(self):
        for lang, helpers, phrase in (
                ("ru", ru, "о чём моё последнее письмо"), ("ru", ru, "сколько писем от банка"),
                ("ru", ru, "кто мне написал про каток"), ("ru", ru, "проверь телеграм и ответь маме"),
                ("ru", ru, "какие уроки в четверг"), ("en", en, "summarize my emails"),
                ("en", en, "what is my latest email about")):
            with self.subTest(phrase):
                self.assertIsNone(self.understood(lang, helpers, phrase))


class Answers(unittest.TestCase):
    def said(self, action, result, **parameters):
        """What `action` says when `life` prints `result`."""
        with mock.patch.object(client.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps(result))), \
                mock.patch.object(actions, "_t", lambda key, **kwargs: " ".join([key, *map(str, kwargs.values())])):
            try:
                return action(command=SimpleNamespace(parameters=parameters)).say
            except api.Failure as failure:
                return str(failure)

    def test_unread_mail(self):
        self.assertEqual(self.said(actions.unread_mail, []), "mail.none 0")
        self.assertEqual(self.said(actions.unread_mail, [{}] * 7), "mail.some 7")
        self.assertEqual(self.said(actions.unread_mail, [{}] * 100), "mail.many 100")

    def test_channels_and_bots_do_not_write(self):
        chats = [{"title": "News", "type": "channel", "username": "news"}, {"title": "B", "type": "user", "username": "a_Bot"},
                 {"title": "Mom", "type": "user", "username": None}]
        self.assertEqual(self.said(actions.unread_messages, {"dialogs": chats}), "messages.some Mom")

    def test_cancelled_lessons(self):
        def lesson(subject, start, end, cancelled=False):
            return {"subject": subject, "start_time": start, "end_time": end, "is_cancelled": cancelled}
        lessons = {"lessons": [lesson("A", "08:00", "09:00", True), lesson("B", "10:00", "11:00"), lesson("C", "12:00", "13:00")]}
        self.assertEqual(self.said(actions.lessons, lessons, day="today"),
                         "lessons.some.today 10:00 13:00 B, C")

    def test_events(self):
        events = {"events": [{"summary": "Trip", "start": "2026-12-15"}, {"summary": "Gym", "start": "2026-12-15T18:00:00+01:00"}]}
        self.assertEqual(self.said(actions.events, events, day="today"), "events.some.today Trip, events.at 18:00 Gym")
        self.assertEqual(self.said(actions.events, {"events": []}, day="tomorrow"), "events.none.tomorrow")

    def test_failure(self):
        self.assertEqual(self.said(actions.unread_mail, {"error": "logged out"}), "unavailable")


class Notes(unittest.TestCase):
    def notes(self, request, life=None, facts=""):
        with mock.patch.object(client, "life", life or mock.Mock(side_effect=client.LifeError("x"))) as called, \
                mock.patch.object(actions, "facts", return_value=facts):
            return actions.notes(request), called

    def test_only_what_fits(self):
        self.assertEqual(self.notes("сделай громче")[0], "")
        with self.assertLogs("plugin: life", "WARNING"):
            notes, _ = self.notes("о чём моё последнее письмо")
        self.assertIn("life gmail get-email", notes)
        self.assertNotIn("calendar", notes)

    def test_nothing_is_looked_up_to_add(self):
        notes, life = self.notes("добавь в календарь стоматолога")
        self.assertIn("create-event", notes)
        life.assert_not_called()

    def test_chats_to_write_to(self):
        life = mock.Mock(return_value={"dialogs": [{"title": "Mom", "type": "user", "id": 5}]})
        notes, _ = self.notes("а ты можешь написать маме что я опоздаю", life)
        self.assertIn("send-message", notes)
        self.assertIn("Mom: 5", notes)

    def test_mails_newest_first(self):
        def life(*args):
            if args[1] == "search-emails":
                return [{"id": id, "date": "", "from": "", "subject": f"subject {id}", "unread": True} for id in "321"]
            return {"body": "see https://example.com/long  here"}
        notes, _ = self.notes("what is my latest email about", life)
        self.assertLess(notes.index("subject 3"), notes.index("subject 2"))
        self.assertIn("\nsee here", notes)

    def test_late_mail_texts_do_not_hold_the_mails(self):
        def life(*args):
            if args[1] == "search-emails":
                return [{"id": id, "date": "", "from": "", "subject": f"subject {id}", "unread": False} for id in "21"]
            if args[-1] == "1":
                client.time.sleep(1)
            return {"body": f"text {args[-1]}"}
        with mock.patch.object(client, "MAX_WAIT", 0.3), mock.patch.object(client, "MAILS_MARGIN", 0.1):
            notes, _ = self.notes("what is my latest email about", life)
        self.assertIn("text 2", notes)
        self.assertIn("subject 1\n(its text: id 1)", notes)

    def test_homework_is_written_at_the_lesson(self):
        day = client.date.today() + client.timedelta(days=1)
        lesson = {"date": str(day), "time": "10:00-11:00", "subject": "History", "room": "1", "note": None,
                  "homework": "read page 5", "is_cancelled": False}
        past = {**lesson, "date": str(day - client.timedelta(days=2)), "homework": "read page 1"}

        def life(*args):
            if args[1] == "get-assignments":
                return [{"subject": "Maths", "title": "Essay", "due_date": "2026-12-20"}]
            return {"days": [{"lessons": [past, lesson] if args[-1] == str(client.date.today()) else []}]}
        for request in ("какая домашка по истории", "посмотри на студии"):
            with self.subTest(request):
                self.assertIn("read page 5", self.notes(request, life)[0])
        notes, _ = self.notes("какая домашка по истории", life)
        self.assertIn("Maths: Essay", notes)
        self.assertNotIn("read page 1", notes)

    def test_what_is_remembered_comes_along(self):
        self.assertEqual(self.notes("какой адрес у школьного друга Стаса", facts="address: X")[0].splitlines()[-1], "address: X")
        self.assertEqual(self.notes("где живёт Стас", facts="friend: X")[0], "friend: X")
        notes = self.notes("добавь в календарь стоматолога", facts="reminders: never")[0]
        self.assertIn("create-event", notes)
        self.assertIn("reminders: never", notes)

    def test_told_how_to_remember_when_it_is_about_the_user(self):
        for request in ("я люблю улун", "мой друг переехал", "my birthday is in may", "запомни это"):
            self.assertIn("life memory remember", self.notes(request)[0])
        for request in ("открой файлы яндекса", "столица франции", "what is photosynthesis"):
            self.assertEqual(self.notes(request)[0], "")


class Memory(unittest.TestCase):
    def facts(self, **life):
        with mock.patch.object(client, "life", **life) as self.life, \
                mock.patch.object(api.conversations, "add") as self.shown:
            return client.facts("- какой у меня адрес")

    def test_facts_a_request_names(self):
        found = {"facts": [{"id": 3, "name": "home address", "value": "Example Street 1", "updated": "2026-12-15"}]}
        self.assertEqual(self.facts(return_value=found), "Saved about the user:\nhome address: Example Street 1 (id 3)")
        self.assertEqual(self.life.call_args.args, ("memory", "recall", "--text=- какой у меня адрес"))
        self.assertEqual(self.shown.call_args.kwargs["parts"][0]["detail"], "home address")

    def test_nothing_known(self):
        self.assertEqual(self.facts(return_value={"facts": []}), "")
        self.shown.assert_not_called()

    def test_a_request_is_answered_without_the_memory_too(self):
        with self.assertLogs("plugin: life", "WARNING"):
            self.assertEqual(self.facts(side_effect=client.LifeError("x")), "")
