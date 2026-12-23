"""The life plugin: mail, Telegram, calendar and school through the user's hub."""
import json
import sys
import unittest
from datetime import datetime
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
studying = sys.modules["plugins.life.studying"]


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
                ("ru", ru, "какой у меня план на сегодня", ("plan", "today")),
                ("ru", ru, "какие у меня планы на завтра", ("plan", "tomorrow")),
                ("ru", ru, "добавь в план позвонить в банк", ("plan_add",)),
                ("ru", ru, "отметь первый и третий пункт сделанными", ("plan_done",)),
                ("ru", ru, "что мне учить сегодня", ("study_next",)),
                ("ru", ru, "сколько я занимался", ("study_time", "today")),
                ("ru", ru, "сколько я занимался на этой неделе", ("study_time", "week")),
                ("ru", ru, "открой сайт для учёбы", ("open_study",)),
                ("ru", ru, "сколько я вешу", ("weight",)),
                ("ru", ru, "я вешу семьдесят пять с половиной килограммов", ("weight_log",)),
                ("ru", ru, "какие у меня напоминания", ("reminders",)),
                ("en", en, "what's my plan", ("plan", "today")),
                ("en", en, "what plans do i have tomorrow", ("plan", "tomorrow")),
                ("en", en, "add to my plan finish the essay", ("plan_add",)),
                ("en", en, "mark the second item as done", ("plan_done",)),
                ("en", en, "what should i study next", ("study_next",)),
                ("en", en, "how long did i study this week", ("study_time", "week")),
                ("en", en, "open the study site", ("open_study",)),
                ("en", en, "how much do i weigh", ("weight",)),
                ("en", en, "i weigh seventy five", ("weight_log",)),
                ("en", en, "do i have any reminders", ("reminders",)),
                ("en", en, "how many new emails do i have", ("unread_mail",)),
                ("en", en, "what classes do i have tomorrow", ("lessons", "tomorrow")),
                ("en", en, "what is on my calendar today", ("events", "today"))):
            with self.subTest(phrase):
                self.assertEqual(self.understood(lang, helpers, phrase), [expected])

    def test_left_to_the_agent(self):
        for lang, helpers, phrase in (
                ("ru", ru, "о чём моё последнее письмо"), ("ru", ru, "сколько писем от банка"),
                ("ru", ru, "кто мне написал про каток"), ("ru", ru, "проверь телеграм и ответь маме"),
                ("ru", ru, "какие уроки в четверг"), ("ru", ru, "какой план на четверг"),
                ("ru", ru, "добавь в план позвонить маме завтра в пять"), ("ru", ru, "добавь в календарь план встречи"),
                ("ru", ru, "добавь это в план"), ("ru", ru, "добавь позвонить в банк в план"),
                ("ru", ru, "вычеркни второй пункт из плана"), ("ru", ru, "что ты повторил"),
                ("ru", ru, "сколько я занимался математикой"), ("ru", ru, "я вешу больше чем вчера"),
                ("en", en, "add to my plan call the bank tomorrow"), ("en", en, "i weigh more than you"), ("en", en, "summarize my emails"),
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


class PlanAndStudy(unittest.TestCase):
    """The actions that read or change what `life plan` and `life study` keep."""
    PLAN = [{"num": 1, "kind": "task", "text": "Essay", "start": None, "status": "open"},
            {"num": 2, "kind": "task", "text": "Gym", "start": "17:00", "status": "open"},
            {"num": 3, "kind": "task", "text": "Laundry", "start": None, "status": "done"},
            {"num": 4, "kind": "note", "text": "Keys", "start": None, "status": "open"}]

    def run_action(self, action, context="", failing=(), events=(), items=None, printed="", result=None, **parameters):
        """What `action` says, and the commands of `life` it ran; those that begin with `failing` fail."""
        ran = []

        def run(command, **_):
            ran.append(command[1:])
            if failing and command[1:len(failing) + 1] == list(failing):
                return SimpleNamespace(stdout="", stderr="no", returncode=1)
            out = (json.dumps({"events": list(events)}) if command[1] == "calendar"
                   else json.dumps({"items": self.PLAN if items is None else items}) if command[2:3] == ["show"]
                   else json.dumps(result) if result is not None else printed)
            return SimpleNamespace(stdout=out, stderr="", returncode=0)

        with mock.patch.object(client.subprocess, "run", run), \
                mock.patch.object(actions, "_t", lambda key, **kwargs: " ".join([key, *map(str, kwargs.values())])):
            try:
                said = action(command=SimpleNamespace(parameters=parameters), context=context).say
            except api.Failure as failure:
                said = str(failure)
        return said, ran

    def test_plan_with_the_calendar(self):
        events = [{"summary": "Dentist", "start": "2026-12-15T10:00:00+01:00"}, {"summary": "Gym", "start": "2026-12-15"}]
        self.assertEqual(self.run_action(actions.plan, events=events, day="today")[0],
                         "plan.items.today Essay; events.at 17:00 Gym plan.notes Keys plan.events events.at 10:00 Dentist")

    def test_nothing_planned(self):
        self.assertEqual(self.run_action(actions.plan, items=[], day="tomorrow")[0], "events.none.tomorrow")
        self.assertEqual(self.run_action(actions.plan, items=self.PLAN[2:3], day="today")[0], "plan.all_done")

    def test_plan_without_the_calendar(self):
        said, _ = self.run_action(actions.plan, failing=("calendar",), items=self.PLAN[:1], day="today")
        self.assertEqual(said, "plan.items.today Essay plan.no_calendar")

    def test_add(self):
        said, ran = self.run_action(actions.plan_add, "дописать эссе")
        self.assertEqual((said, ran), ("plan.added Дописать эссе", [["plan", "add", "--", "Дописать эссе"]]))
        self.assertEqual(self.run_action(actions.plan_add, "x", failing=("plan", "add"))[0], "plan.failed")

    def test_done(self):
        with mock.patch.object(api, "lang_utils", ru):
            said, ran = self.run_action(actions.plan_done, "первый второй сделанными")
            self.assertEqual((said, ran[-1]), ("plan.done Essay; Gym", ["plan", "done", "1", "2"]))
            said, ran = self.run_action(actions.plan_done, "девятый")
        self.assertEqual((said, len(ran)), ("plan.no_item", 1))

    def test_study_next(self):
        feed = "Today 2026-12-15: 0% of the 60 min goal\n  [block     ] {}   Maths / {}  (maths/vectors/lines)\n"
        for line, expected in ((("review", "Vectors: Vectors"), "study.review Maths Vectors"),
                               (("new   ", "Vectors: Lines"), "study.new Maths Vectors: Lines")):
            self.assertEqual(self.run_action(actions.study_next, printed=feed.format(*line))[0], expected)
        self.assertEqual(self.run_action(actions.study_next, printed="Today: 100%\n")[0], "study.nothing")

    def test_study_time(self):
        logged = {"by_kind": {"study": {"count": 2, "totals": {"minutes": 60}}}}
        self.assertTrue(self.run_action(actions.study_time, result=logged, span="week")[0].startswith("study.time.week "))
        self.assertEqual(self.run_action(actions.study_time, result={"by_kind": {}}, span="yesterday")[0], "study.none.yesterday")

    def test_weight(self):
        for lang, context, expected in (("ru", "пятьдесят с половиной", 50.5), ("ru", "50 5", 50.5), ("ru", "пять", None),
                                        ("ru", "восемьдесят один и четыре килограмма", 81.4), ("en", "seventy five", 75),
                                        ("en", "50 and a half", 50.5), ("en", "seventy five apples", None)):
            with self.subTest(context):
                self.assertEqual(actions._weight(context, lang=lang), expected)
        with mock.patch.object(api, "lang_utils", en):
            said, ran = self.run_action(actions.weight_log, "seventy five")
        self.assertEqual((said, ran), ("weight.logged seventy-five kilograms", [["plan", "weight", "75"]]))

    def test_reminders(self):
        at = client.date.today() + client.timedelta(days=1)
        result = {"scheduled": [{"message_id": 1, "send_at": f"{at} 09:00", "text": "Water the plants"}]}
        self.assertEqual(self.run_action(actions.reminders, result=result)[0],
                         "reminders.some reminders.at day.tomorrow 09:00 Water the plants")
        self.assertEqual(self.run_action(actions.reminders, result={"scheduled": []})[0], "reminders.none")


class StudySession(unittest.TestCase):
    """`stewart --study`, and what the agent and "how long did I study" know of it."""

    def setUp(self):
        studying.FILE.unlink(missing_ok=True)
        self.addCleanup(studying.FILE.unlink, missing_ok=True)
        self.logged, self.ran = [], []

    def hub(self, *args):
        self.ran.append(args)
        if args[:2] == ("log", "query"):
            return json.dumps({"entries": self.logged})
        if args[:3] == ("study", "plan", "status"):
            return "Commands:" if args[3] == "cooking" else "Maths"
        return "Logged"

    def study(self, at, *args):
        """What `stewart --study ARGS` prints at the time `at`."""
        with mock.patch.object(studying, "_now", return_value=datetime.fromisoformat(f"2026-12-{at}")), \
                mock.patch.object(studying, "_hub", self.hub):
            return studying.run(list(args))

    def test_breaks_do_not_count(self):
        self.study("23 14:00", "start", "maths", "Paper 1")
        self.assertIn("30 min without breaks since 14:00, on a break since 14:30", self.study("23 14:30", "break"))
        self.study("23 14:45", "resume")
        self.assertIn("40 min", self.study("23 14:55", "status"))
        self.assertEqual(self.study("23 15:15", "stop", "Paper 1 done"), "Ended maths: studied 60 min, logged.")
        self.assertEqual(self.ran[-1], ("study", "plan", "session", "maths", "60", "Paper 1 done (14:00-15:15)"))
        self.assertIsNone(studying.current())

    def test_another_subject(self):
        self.study("23 14:00", "start", "maths")
        said = self.study("23 14:50", "start", "economics", "Essay")
        self.assertTrue(said.startswith("Ended maths: studied 50 min, logged. Study session: economics (Essay), 0 min"), said)
        with self.assertRaisesRegex(ValueError, "no subject"):
            self.study("23 15:00", "start", "cooking")
        self.assertEqual(studying.current()["subject"], "economics")

    def test_said_later(self):
        self.study("23 14:10", "start", "maths", "--at", "14:00")
        self.study("23 14:11", "start", "maths", "--at", "13:50")
        self.study("23 15:00", "break")
        self.assertIn("40 min", self.study("23 15:00", "break", "--at", "14:30"))
        with self.assertRaises(ValueError):
            self.study("23 15:00", "resume", "--at", "14:20")

    def test_forgotten_end(self):
        self.study("22 20:00", "start", "maths")
        for asked in (["stop"], ["break"], ["start", "maths"], ["start", "physics"]):
            with self.subTest(asked), self.assertRaisesRegex(ValueError, "Ask the user"):
                self.study("23 10:00", *asked)
        self.assertEqual(self.study("23 10:00", "stop", "--at", "21:30"), "Ended maths: studied 90 min, logged.")
        self.assertEqual((self.ran[-1][:2], self.ran[-1][-1]), (("log", "add"), "2026-12-22 21:30"))

    def test_the_next_day_after_a_break_is_another_session(self):
        self.study("22 20:00", "start", "maths", "Paper 1")
        self.study("22 21:00", "break")
        self.assertTrue(self.study("23 10:00", "resume").startswith(
            "Ended maths: studied 60 min, logged. Study session: maths (Paper 1), 0 min"))

    def test_logged_by_another_agent_meanwhile(self):
        self.logged = [{"data": {"subjects": ["maths"], "minutes": 45}}, {"data": {"subjects": ["physics"], "minutes": 9}}]
        self.study("23 14:00", "start", "maths")
        self.assertIn("45 of them were logged already", self.study("23 15:00", "stop"))
        self.assertEqual(self.ran[-1][3:5], ("maths", "15"))

    def test_kept_if_it_cannot_be_logged(self):
        self.study("23 14:00", "start", "maths")
        with mock.patch.object(self, "hub", side_effect=ValueError("no")), self.assertRaises(ValueError):
            self.study("23 15:00", "stop")
        self.assertEqual(studying.current()["subject"], "maths")

    def test_nothing_runs(self):
        with self.assertRaisesRegex(ValueError, "No study session"):
            self.study("23 15:00", "break")

    def test_the_agent_knows_while_it_runs(self):
        with mock.patch.object(actions, "facts", return_value=""), \
                mock.patch.object(actions, "overviews", return_value=[]) as overviews:
            self.assertEqual(actions.notes("вернулся продолжаем"), "")
            self.assertIn("stewart --study start", actions.notes("давай сейчас учиться"))
            self.assertEqual(overviews.call_args[0][0][0], "plan")
            self.study("23 14:00", "start", "maths")
            notes = actions.notes("вернулся продолжаем")
        self.assertIn("stewart --study resume", notes)
        self.assertIn("Study session: maths", notes)

    def test_study_time_with_what_runs(self):
        self.study("23 14:00", "start", "maths")
        self.study("23 14:20", "break")
        command = SimpleNamespace(parameters={"span": "today"})
        with mock.patch.object(studying, "_hub", self.hub), mock.patch.object(actions, "life", return_value={"by_kind": {}}):
            self.assertEqual(actions.study_time(command=command).view["detail"], "20 min")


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

    def test_the_plan_comes_along(self):
        with mock.patch.object(client, "life_text", return_value="  1  Essay\n"):
            for request in ("я закончил эссе", "вычеркни второй пункт", "добавь в план эссе завтра", "i finished the essay"):
                with self.subTest(request):
                    notes, _ = self.notes(request)
                    self.assertIn("1  Essay", notes)
                    self.assertIn("life plan done", notes)

    def test_topics(self):
        with mock.patch.object(client, "overviews", return_value=[]), mock.patch.object(actions, "overviews", return_value=[]):
            for request, command in (
                    ("что нового на гитхабе", "life issues"), ("найди файл на гугл диске", "life drive"),
                    ("как доехать до вокзала", "life maps get-directions"), ("сколько у меня подписчиков", "life stats"),
                    ("включи компьютер", "life pc wake"), ("какие у меня рекорды в жиме, жал", "life log gym-query"),
                    ("отмени напоминание", "life telegram delete-scheduled"), ("открой пейпер по физике", "study-get-ib-resources"),
                    ("напиши учителю", "life studieplus send-message"), ("find a video about cats", "life youtube search"),
                    ("convert this file to pdf", "life system convert-file"), ("что лайкнуто в тикток", "life tiktok")):
                with self.subTest(request):
                    self.assertIn(command, self.notes(request)[0])
            self.assertNotIn("life drive", self.notes("открой дискорд")[0])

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
