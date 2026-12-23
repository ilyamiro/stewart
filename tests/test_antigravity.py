"""The agent plugin: its session, models, requests and what it shows."""
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from api import shown
from api.conversations import Conversations
from api.plugins import load_plugin
from tests.helpers import api, assistant, manager
from utils.constants import DEFAULT_PLUGINS_DIR
from utils.lang import en, ru

PLUGIN = DEFAULT_PLUGINS_DIR / "antigravity"


class Understood(unittest.TestCase):
    def check(self, lang, helpers, expected, phrases):
        commands = manager(lang)
        for phrase in phrases:
            with self.subTest(phrase):
                self.assertEqual(commands.understood(*commands.match(phrase), helpers.is_quantity), expected)

    def test_commands(self):
        self.check("ru", ru, True, (
            "открой телеграм", "сделай чуть громче", "сделай громче на двадцать процентов", "открой ютуб и сделай громче",
            "поставь таймер на двадцать пять минут", "включи песню группа крови на рукаве", "открой мне браузер пожалуйста",
            "привет открой файлы", "понял а слушай ты можешь найти видео про котов",
            "э увеличь громкость", "окей закрой окно", "ну короче так закрой окно", "отлично что у меня по здоровью батарее",
            # known by their part of speech, in any form
            "эээ ммм закрой окно", "блин закрой окно", "ну-ка закрой своё окно", "закрой окно тоже", "закрой мне это окно",
            # oblique numerals, fractions, extrema and units on quantity commands
            "установи громкость до пятидесяти", "поставь таймер на полчаса", "поставь таймер на полторы минуты",
            "установи яркость на минимум", "выключи компьютер через полчаса",
            # self-corrections and shared-verb conjunctions
            "открой ютуб, нет, телеграм", "сделай громче, нет, тише", "открой ютуб и телеграм",
            # everyday Russian phrases that used to hit the agent
            "какая сегодня погода", "сколько градусов", "который час", "какой сегодня день недели",
            "таймер на пять минут", "громче", "тише", "громкость пятьдесят", "ярче", "темнее",
            "сколько заряда", "открой гитхаб", "открой переводчик", "поставь на паузу",
            # dates, day-of-week, timers
            "какое сегодня число", "какой день недели двадцать пятого декабря", "какой день недели завтра",
            "отмени таймер", "сколько осталось на таймере",
            # workspace, clipboard, volume readout, disk, network
            "переключи на третий рабочий стол", "перенеси окно на второй рабочий стол",
            "прочитай буфер обмена", "какая громкость", "громкость на максимум",
            "сколько места на диске", "статус сети",
            # A2/A3/C5: percent vs duration, bare volume/brightness readouts, night light strength
            "увеличь громкость до пятидесяти", "сделай тише на половину",
            "увеличь яркость до восьмидесяти", "включи ночной режим на 50 процентов",
            "громкость", "яркость",
            # C3 & C6: full dates with year/past and polite telling lead-ins before questions
            "какой день недели первое января 2027", "какой день недели был первого января",
            "какой завтра день недели",
            "скажи сколько осталось на таймере", "подскажи сколько осталось на таймере",
            "скажи какая сегодня погода", "подскажи какая громкость",
            "скажи какой день недели завтра", "подскажи сколько заряда"))
        self.check("en", en, True, (
            "open telegram", "um okay open telegram", "set a timer for twenty five minutes", "please open the browser",
            "set timer for half an hour", "set timer for a minute", "set volume to fifty percent",
            "ummm would you please open telegram", "hello sure close the window", "what's the time",
            "open youtube and telegram", "open youtube, no, telegram",
            # everyday English phrases that used to hit the agent
            "what's the weather", "how is the weather", "what is the temperature", "what day is today",
            "timer for five minutes", "louder", "quieter", "volume 50", "mute", "unmute", "pause",
            "brighter", "dimmer", "how much battery", "restart computer", "open github", "open translate",
            # dates, day-of-week, timers
            "what's today's date", "what day of the week is december 25", "what day is tomorrow",
            "cancel timer", "list timers",
            # workspace, clipboard, volume readout, disk, network
            "switch to workspace 3", "move window to workspace 2", "read clipboard",
            "what is the volume", "volume max", "how much disk space", "wifi status",
            # A2/A3/C5
            "turn volume up to 50", "turn volume down by half", "increase brightness to eighty",
            "set night light to 50 percent", "volume", "brightness",
            # C3 & C6: full dates with year/past and polite telling lead-ins before questions
            "what day of the week is first january 2027", "what day of the week was january 1st",
            "tell me how much time is left on the timer", "tell me what's the weather",
            "tell me the battery level", "tell me what day tomorrow is"))

    def test_more_than_commands(self):
        self.check("ru", ru, False, (
            "не открывай телеграм", "открой телеграм и напиши маме", "открой файлы где я писал про физику",
            "сколько будет два на два", "создай файл идеи", "если громко то сделай тише", "",
            "привет", "а ты можешь", "понял а почему ты не можешь открыть файлы", "отлично", "окей открой файлы про физику", "завтра закрой окно",
            "закрой все окна", "как закрыть окно", "закрой окно обратно", "закрой его окно", "нет закрой окно",
            # quantities must not be ignored on commands that do not accept them
            "открой телеграм через десять минут", "закрой два окна", "закрой третье окно",
            "погода на три дня", "сделай скриншот через пять секунд",
            # wrong quantity kind for command (A3)
            "сделай тише на минуту", "сделай громче через десять минут",
            "увеличь яркость через пять минут", "включи ночной режим на час",
            "поставь таймер на 50 процентов", "выключи компьютер на 50 процентов",
            "переключи рабочий стол через пять минут",
            # bare workspace without target (C5) and bare play_song / incomplete date
            "рабочий стол", "воркспейс", "переключи рабочий стол", "перенеси окно на рабочий стол",
            "включи песню", "какой день недели в январе",
            # there are no alarms, nor two timers in one request
            "поставь будильник на семь", "разбуди меня через час", "поставь таймер на пять и на десять минут",
            # telling words before non-query actions must still go to agent (C6)
            "скажи открой телеграм", "скажи выключи компьютер", "скажи поставь таймер на 5 минут",
            "скажи как закрыть окно", "скажи маме привет",
            # rejected corrections must not run
            "открой ютуб, нет, не надо", "открой ютуб, нет, напиши маме",
            "какой день недели когда я пошёл в школу"))
        self.check("en", en, False, (
            "don't open telegram", "open telegram and write to mom", "what is in my downloads",
            "close two windows", "open telegram in ten minutes", "weather for three days",
            "did you close the window", "how do i close the window", "open youtube, no, never mind",
            "what day is my dentist appointment",
            # wrong quantity kind for command (A3)
            "turn volume down for a minute", "turn volume up in ten minutes",
            "increase brightness in five minutes", "turn on night light for an hour",
            "set timer to 50 percent", "switch workspace in five minutes",
            # bare workspace without target (C5) and bare play_song / incomplete date
            "workspace", "switch workspace", "move window to workspace",
            "play", "what day of the week is january",
            # there are no alarms, nor two timers in one request
            "set an alarm for seven", "wake me up in an hour", "set a timer for five and for ten minutes",
            # telling words before non-query actions must still go to agent (C6)
            "tell me close window", "tell me set a timer for 5 minutes", "tell me how to close the window"))


class RequestHandlers(unittest.TestCase):
    def setUp(self):
        self.handler = mock.Mock(return_value=True)
        for patcher in (mock.patch.object(api, "request_handlers", [self.handler]), mock.patch.object(api, "say"),
                        mock.patch.object(assistant, "do")):
            patcher.start()
            self.addCleanup(patcher.stop)
        assistant.last_time = 0

    def test_taken_over(self):
        assistant.handle("стюарт открой телеграм и напиши маме")
        self.assertEqual(self.handler.call_args.args, ("открой телеграм и напиши маме",))
        self.assertFalse(self.handler.call_args.kwargs["understood"])
        self.assertTrue(self.handler.call_args.kwargs["addressed"])
        assistant.do.assert_not_called()

    def test_declined(self):
        self.handler.return_value = False
        assistant.handle("открой телеграм")
        self.assertTrue(self.handler.call_args.kwargs["understood"])
        assistant.do.assert_called_once()

    def test_never_taken_over(self):
        with mock.patch.object(assistant, "_last_command", None):
            for said in ("стоп", "засыпай", "повтори ответ"):
                self.handler.reset_mock()
                assistant.handle(said)
                self.handler.assert_not_called()
            assistant.handle("стоп и напиши маме")  # not understood: the agent may know what is meant
            self.handler.assert_called_once()

    def test_commands_run_early_are_left_out(self):
        command = api.manager.find("сделай громче")[0][0]
        assistant.handle("сделай громче и открой телеграм для мамы", [(command, "")])
        self.assertEqual(self.handler.call_args.args, ("открой телеграм для мамы",))
        self.handler.reset_mock()
        assistant.handle("сделай громче", [(command, "")])
        self.handler.assert_not_called()

    def test_addressed(self):
        with mock.patch.dict(api.config["settings"]["trigger"], {"trigger-mode": "disabled"}):
            for said, addressed in (("приходи завтра", False), ("стюарт что там завтра", True)):
                assistant.heard(said)
                self.assertEqual(self.handler.call_args.kwargs["addressed"], addressed)

    def test_free_speech(self):
        stt = mock.Mock(backend="vosk")
        with mock.patch.dict(api.config["settings"], {"text-mode": False}), \
                mock.patch.dict(api.config["audio"]["stt"], {"speech-mode-restricted": True}), \
                mock.patch.object(assistant, "stt", None):
            assistant._prepare(stt)
            result = assistant.grammar_restrict(command=api.Command(["x"], "x", parameters={"way": "off"},
                                                                    responses=["restricted"]))
        stt.switch_to_unrestricted.assert_called_once()
        stt.switch_to_restricted.assert_not_called()
        self.assertIn(result.say, api.config["answers"]["stt_free_only"])

    def test_restricted_speech_without_handlers(self):
        stt = mock.Mock(backend="vosk")
        with mock.patch.dict(api.config["settings"], {"text-mode": False}), mock.patch.object(api, "request_handlers", []), \
                mock.patch.dict(api.config["audio"]["stt"]), mock.patch.object(assistant, "stt", stt):
            result = assistant.grammar_restrict(command=api.Command(["x"], "x", parameters={"way": "off"},
                                                                    responses=["restricted"]))
        stt.switch_to_restricted.assert_called_once()
        self.assertIsNone(result)  # its fixed response is said


class PluginLoading(unittest.TestCase):
    def load(self, config):
        app = SimpleNamespace(config={"plugins": config}, lang="en", locales=mock.Mock(), add_commands=mock.Mock())
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / "manifest.yaml").write_text("name: sample\nenabled: false\nsettings: {a: 1, b: 2}\n")
            (directory / "actions.py").write_text("from .other import VALUE\n")
            (directory / "other.py").write_text("VALUE = 5\n")
            load_plugin(app, directory)
        return app

    def test_disabled_by_default(self):
        self.load({}).add_commands.assert_not_called()
        self.assertNotIn("antigravity", [c.action for c in api.manager.commands])

    def test_enabled(self):
        app = self.load({"sample": {"enabled": True, "b": 3}})
        app.add_commands.assert_called_once()
        self.assertEqual(app.config["plugins"]["sample"], {"enabled": True, "a": 1, "b": 3})
        self.assertEqual(sys.modules["plugins.sample.actions"].VALUE, 5)


# Stands in for agy: answers with the number of the message, its arguments, or fails as the message says.
FAKE_AGY = '''
import json, sys, time
def out(**event): print(json.dumps(event), flush=True)
def tool(): out(event="step_update", step_update={"step_type": "tool", "state": "ACTIVE", "tool_info": {"parameters": {}}})
if "lost" in sys.argv: sys.exit(1)
out(event="init", conversation_id="c1")
for number, line in enumerate(sys.stdin, 1):
    text = json.loads(line)["message"]["content"]
    if text == "hang": time.sleep(60)
    if text == "crash" and "c1" not in sys.argv: sys.exit(1)
    if text == "act and crash": tool(); open("acted", "a").write("x"); sys.exit(1)
    out(event="result", result={"status": "SUCCESS", "response": f"{number} {' '.join(sys.argv[5:])}"})
'''


def load_antigravity():
    with mock.patch.dict(api.config["plugins"], {"antigravity": {"enabled": True}}), \
            mock.patch.object(api, "start_hooks", []), mock.patch.object(api, "add_commands"), \
            mock.patch.dict(api.actions):
        load_plugin(api, PLUGIN)
    return sys.modules["plugins.antigravity.actions"], sys.modules["plugins.antigravity.session"]


class SessionTest(unittest.TestCase):
    def setUp(self):
        _, self.module = load_antigravity()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        (self.cwd / "agy.py").write_text(FAKE_AGY)

    def session(self, **kwargs):
        session = self.module.Session([sys.executable, "agy.py"], self.cwd, **kwargs)
        self.addCleanup(session.stop)
        return session

    def test_one_process_answers_every_message(self):
        session = self.session()
        self.assertEqual([session.ask("a", 5), session.ask("b", 5)], ["1", "2"])
        self.assertEqual(session.conversation, "c1")

    def test_asked_again_after_a_crash(self):
        session = self.session()
        self.assertEqual(session.ask("crash", 5), "1 --conversation c1")

    def test_not_asked_again_once_it_acted(self):
        with self.assertRaises(self.module.SessionError):
            self.session().ask("act and crash", 5)
        self.assertEqual((self.cwd / "acted").read_text(), "x")

    def test_lost_conversation(self):
        self.assertEqual(self.session(conversation="lost").ask("a", 5), "1")

    def test_timeout(self):
        session = self.session()
        with self.assertRaises(self.module.SessionError):
            session.ask("hang", 0.5)
        self.assertIn("c1", session.ask("a", 5))

    def test_stopped(self):
        session = self.session()
        threading.Timer(0.5, lambda: (session.stop(), session.start())).start()
        with self.assertRaises(self.module.Stopped):
            session.ask("hang", 30)
        self.assertIn("c1", session.ask("a", 5))


class Routing(unittest.TestCase):
    def setUp(self):
        self.actions, _ = load_antigravity()
        patcher = mock.patch.object(self.actions, "_requests")
        patcher.start()
        self.addCleanup(patcher.stop)

    def takes(self, understood=False, addressed=True, action="volume"):
        return self.actions.take_request("x", [SimpleNamespace(action=action)], understood, addressed)

    def test_takes_what_is_not_understood(self):
        self.assertTrue(self.takes())
        self.assertFalse(self.takes(understood=True))
        self.assertTrue(self.takes(understood=True, action="find"))

    def test_overheard_speech(self):
        self.assertFalse(self.takes(addressed=False))
        with mock.patch.object(self.actions, "_answered", time.time()):
            self.assertTrue(self.takes(addressed=False))

    def test_without_the_wake_word(self):
        with mock.patch.dict(self.actions.settings, {"without-wake-word": True}):
            self.assertTrue(self.takes(addressed=False))
            self.assertFalse(self.takes(addressed=False, understood=True))

    def test_answer_to_its_question(self):
        with mock.patch.object(self.actions, "_answered", time.time()), mock.patch.object(self.actions, "_asked", True), \
                mock.patch.object(api, "trace") as trace:
            self.assertTrue(self.takes(understood=True, addressed=False))
            self.assertTrue(trace.call_args.kwargs["why"].startswith("the reply to its question"))

    def test_question_detection_and_reset(self):
        session = mock.Mock(conversation="c1", ask=mock.Mock(return_value='Отправить письмо?» '))
        with mock.patch.object(self.actions, "_session", session), mock.patch.object(api, "say_sync"):
            self.actions._answer(self.actions.Turn("отправь письмо", api.conversations.current))
            self.assertTrue(self.actions._asked)
            self.actions._resume(None)
            self.assertFalse(self.actions._asked)
            self.assertEqual(self.actions._answered, 0.0)

    def test_programs(self):
        with mock.patch.object(api, "knowledge_sources", [lambda: "known", lambda: ""]):
            self.actions._configure()
        self.assertIn("(Wayland)", self.actions.HOME.joinpath("config/agents/stewart.md").read_text())
        self.assertIn("\nknown\n", self.actions.HOME.joinpath("config/agents/stewart.md").read_text())
        listed = sys.modules["plugins.desktop.actions"].programs()
        self.assertIn("открой телеграм: Telegram", listed)
        self.assertNotIn("killall", listed)
        self.assertNotIn("bluetoothctl", listed)
        self.assertNotIn("gio trash", listed)


class Guard(unittest.TestCase):
    """The hook that refuses commands which delete files for good or suspend, shut down or restart the computer."""

    def decision(self, command):
        call = {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}}
        guard = Path(__file__).parents[1] / "plugins/antigravity/guard.py"
        return json.loads(subprocess.run([sys.executable, "-S", "-I", str(guard)], input=json.dumps(call), text=True,
                                         capture_output=True, check=True).stdout)["decision"]

    def test_refused(self):
        for command in ("rm a", "cd b && rm -rf a", "ls | xargs rm", "/bin/rm a", "\\rm a", "bash -c 'rm a'",
                        "$(which rm) a", "find . -name a -delete", "find . -exec rm {} +", "unlink a", "git rm a",
                        "git clean -fd", "rsync -a --delete a/ b/", "gio remove a", "gio trash --empty",
                        "python3 -c 'import os; os.remove(\"a\")'", "python3 -c 'import shutil; shutil.rmtree(\"a\")'",
                        "systemctl suspend", "sleep 1 && systemctl poweroff", "sudo shutdown now", "ls; reboot",
                        "loginctl suspend", "serpantinum suspend", "systemctl hibernate",
                        "life plan rm 2 && rm a", "life drive delete-file --file-id a --permanent"):
            with self.subTest(command):
                self.assertEqual(self.decision(command), "deny")

    def test_allowed(self):
        for command in ("gio trash a", "docker run --rm a", "ls ~/farm/alarm", "cat a.rm", "mv a b",
                        "life calendar delete-event --event-id a", "playerctl next", "grep -rn reboot src",
                        "systemctl --user status a", "cat shutdown.md", "life plan rm 2", "life drive delete-file --file-id a"):
            with self.subTest(command):
                self.assertEqual(self.decision(command), "allow")


class AgentTest(unittest.TestCase):
    """The agent with a fake session, and conversations of its own."""

    def setUp(self):
        self.actions, _ = load_antigravity()
        self.session = mock.Mock(conversation="c1", ask=mock.Mock(return_value="Готово."))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.chats = Conversations(api.events, mock.Mock(read=mock.Mock(return_value=None)), Path(directory.name))
        for patcher in (mock.patch.object(self.actions, "_session", self.session), mock.patch.object(api, "say_sync"),
                        mock.patch.object(api.speech, "say"), mock.patch.object(api, "conversations", self.chats),
                        mock.patch.object(api, "note_sources", []), mock.patch.object(self.actions, "_answered", 0.0),
                        mock.patch.object(self.actions, "_asked", False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def sent(self, request="верни как было"):
        message = self.chats.add("user", text=request)
        self.actions._answer(self.actions.Turn(request, message["chat"], message=message))
        return self.session.ask.call_args.args[0]


class DoneMeanwhile(AgentTest):
    """What the agent is told of the voice commands."""

    def run_command(self, request, action=lambda **_: None, early=False, **options):
        """A voice command as app/app.py runs it."""
        command = api.Command(["x"], "x", **options)
        running = shown.Shown(self.chats, command, request)
        message = None if early else running.add("running")
        try:
            running.came_to(action())
        except RuntimeError:
            self.chats.update(message, state="error")
        return message or running.add("done")


    def test_words_result_and_answer(self):
        def louder(**_):
            return api.Result(detail="+25%")

        def weather(**_):
            return api.Result("Идёт снег.", detail="0°")

        self.run_command("сделай громче", louder, responses=["Да, сэр"])["time"] -= 190
        self.run_command("какая погода", weather, early=True)["time"] -= 7300
        self.assertEqual(self.sent(), "(Done meanwhile by voice commands: 3 min ago сделай громче (+25%); "
                                      "2 h ago какая погода (0°) → Идёт снег.)\nверни как было")

    def test_told_once(self):
        self.run_command("открой телеграм")
        self.assertIn("just now открой телеграм", self.sent())
        self.assertEqual(self.sent(), "верни как было")
        self.run_command("закрой окно")
        self.chats.messages = self.chats._load(self.chats.current)  # as after a restart
        sent = self.sent()
        self.assertIn("закрой окно", sent)
        self.assertNotIn("телеграм", sent)

    def test_only_voice_commands(self):
        self.chats.add("tool", name="run_command", title="ls", input="ls", output="", state="done", parts=[{}])
        self.assertEqual(self.sent(), "верни как было")

    def test_failed(self):
        self.run_command("открой гитхаб", mock.Mock(side_effect=RuntimeError, __name__="x"))
        self.assertIn("открой гитхаб (failed)", self.sent())

    def test_short(self):
        for number in range(12):
            self.run_command(f"команда {number}", lambda **_: api.Result("слово " * 100))
        sent = self.sent()
        self.assertNotIn("команда 1 ", sent)
        self.assertIn("команда 2 ", sent)
        self.assertLess(len(sent), 10 * 200)

    def test_run_by_the_assistant(self):
        with mock.patch.dict(api.actions, {"media.volume": lambda **_: api.Result(detail="+25%")}), \
                mock.patch.object(api, "request_handlers", []):
            assistant.handle("сделай громче")
        assistant._action_executor.submit(lambda: None).result()
        self.assertIn("just now сделай громче (+25%)", self.sent())


class Failures(AgentTest):
    """What fails on the way to the agent is logged, and the user still gets an answer."""

    def test_failing_notes_are_left_out(self):
        def broken(request):
            raise OSError("food.db is locked")

        with mock.patch.object(api, "note_sources", [broken, lambda request: "useful"]), \
                self.assertLogs("plugin: antigravity", "ERROR"):
            self.assertEqual(self.sent("сколько я съел"), "сколько я съел\n[useful]")
        api.say_sync.assert_called_once()

    def test_unexpected_error_is_answered(self):
        self.session.ask.side_effect = KeyError("result")
        with self.assertLogs("plugin: antigravity", "ERROR"):
            self.sent()
        self.assertIn("Антигравити", api.say_sync.call_args.args[0])


class Chats(AgentTest):
    """A request stays in the conversation it was made in, whichever is opened meanwhile."""

    def setUp(self):
        super().setUp()
        self.session.conversation = None
        self.request = self.chats.add("user", text="сколько я съел")
        self.chat = self.request["chat"]

    def test_opening_another_chat_does_not_stop_the_agent(self):
        asked, go_on = threading.Event(), threading.Event()

        def ask(*_):
            asked.set()
            go_on.wait(5)
            return "Немного."

        self.session.ask.side_effect = ask
        thread = threading.Thread(target=self.actions._answer,
                                  args=(self.actions.Turn("сколько я съел", self.chat, True, self.request),))
        thread.start()
        self.assertTrue(asked.wait(5))
        self.chats.new()
        go_on.set()
        thread.join(5)
        self.session.stop.assert_not_called()
        self.assertEqual(self.chats.messages, [])
        self.assertEqual(self.chats.messages_of(self.chat)[-1]["text"], "Немного.")

    def test_queued_request_is_answered_in_its_chat(self):
        queue = mock.Mock()
        api.handling(self.request)
        with mock.patch.object(self.actions, "_requests", queue):
            self.assertTrue(self.actions.take_request("сколько я съел", [], False, True, typed=True))
        self.chats.new()
        func, turn = queue.submit.call_args.args
        func(turn)
        self.assertEqual(self.chats.messages_of(self.chat)[-1]["text"], "Готово.")
        self.assertEqual(self.chats.messages, [])

    def test_agent_conversation_of_the_chat_is_resumed(self):
        api.runtime.write(self.actions._key(self.chat), {"id": "of A", "time": time.time()})
        self.addCleanup(api.runtime.delete, self.actions._key(self.chat))
        self.sent()
        self.assertEqual(self.session.conversation, "of A")
        self.session.stop.assert_called_once()
