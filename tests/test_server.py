"""The desktop app's server and the microphone's events."""
import json
import os
import shutil
import socket
import sys
import tempfile
import time
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest import mock

import numpy as np

from api.conversations import NEW_AFTER, Conversations
from api.events import EventLogger
from app.server import Server
from tests.helpers import Inline, api, assistant
from tests.test_antigravity import load_antigravity
from utils import config, settings
from utils.constants import USER_CONFIG_DIR


class ConversationsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name) / "conversations"
        self.stored = {}
        self.runtime = mock.Mock(read=self.stored.get, write=self.stored.__setitem__)
        self.conversations = self.load()

    def load(self):
        return Conversations(EventLogger(), self.runtime, self.directory)

    def texts(self, conversations):
        return [m["text"] for m in conversations.messages]

    def test_kept_from_the_first_request_on(self):
        self.conversations.add("assistant", text="hello")
        self.assertFalse(self.directory.exists())
        self.conversations.add("user", text="open  files")
        self.assertEqual([c["title"] for c in self.conversations.chats()], ["open files"])
        self.assertEqual(self.texts(self.load()), ["hello", "open  files"])

    def test_changed_message(self):
        self.conversations.add("user", text="a")
        done = self.conversations.add("tool", state="running")
        self.conversations.add("tool", state="running")
        self.conversations.update(done, state="done")
        self.assertEqual([m.get("state") for m in self.load().messages], [None, "done", "stopped"])

    def test_trace(self):
        request = self.conversations.add("user", text="a", trace={"build": "1"})
        tool = self.conversations.add("tool", state="running")
        self.conversations.trace(request, route="agent")
        self.conversations.trace(request, why="not understood")
        self.conversations.update(tool, state="done")
        stored = self.load().messages
        self.assertEqual(stored[0]["trace"], {"build": "1", "route": "agent", "why": "not understood"})
        self.assertGreaterEqual(stored[1]["ended"], stored[1]["time"])

    def test_change_in_a_conversation_left_meanwhile(self):
        self.conversations.add("user", text="a")
        chat = self.conversations.current
        tool = self.conversations.add("tool", state="running")
        self.conversations.new()
        self.conversations.update(tool, state="done")
        self.assertEqual(self.conversations.messages, [])
        self.conversations.open(chat)
        self.assertEqual(self.conversations.messages[1]["state"], "done")

    def test_added_to_a_conversation_left_meanwhile(self):
        self.conversations.add("user", text="a")
        chat = self.conversations.current
        self.conversations.new()
        tool = self.conversations.add("tool", chat=chat, state="running")
        self.conversations.add("assistant", chat=chat, text="b")
        self.assertEqual(self.conversations.messages, [])
        self.conversations.open(chat)
        self.conversations.update(tool, state="done")  # shown, and given to an app that connects now
        self.assertEqual([m.get("state") for m in self.conversations.messages], [None, "done", None])
        self.assertEqual(self.conversations.messages_of(chat)[-1]["text"], "b")

    def test_new_one_after_a_long_pause(self):
        self.conversations.add("user", text="a")
        first = self.conversations.current
        with mock.patch("time.time", return_value=time.time() + NEW_AFTER + 1):
            self.conversations.add("user", text="b")
            self.assertEqual(self.texts(self.conversations), ["b"])
            self.conversations.open(first)  # on purpose, so it is continued
            self.conversations.add("user", text="c")
            self.assertEqual(self.texts(self.conversations), ["a", "c"])

    def test_chosen_in_the_app(self):
        self.conversations.add("user", text="a")
        first = self.conversations.current
        self.conversations.new()
        self.conversations.add("user", text="b")
        second = self.conversations.current
        with mock.patch.dict("os.environ", STEWART_CHAT="new"):
            started = self.load()
            self.assertNotIn(started.current, (first, second))
            self.assertEqual(started.messages, [])
            self.assertEqual(self.load().current, second)  # the choice is for one start only
        with mock.patch("time.time", return_value=time.time() + NEW_AFTER + 1), \
                mock.patch.dict("os.environ", STEWART_CHAT=first):
            started = self.load()
            started.add("user", text="c")  # however old the conversation is
            self.assertEqual(self.texts(started), ["a", "c"])
            self.assertEqual(self.stored["conversation"], first)

    def test_delete(self):
        self.conversations.add("user", text="a")
        chat = self.conversations.current
        self.conversations.delete("../x")
        self.conversations.delete(chat)
        self.assertEqual((self.conversations.chats(), self.conversations.messages), ([], []))
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_pin(self):
        self.conversations.add("user", text="a")
        first = self.conversations.current
        self.conversations.new()
        self.conversations.add("user", text="b")
        second = self.conversations.current
        self.conversations.pin(first, True)
        self.conversations.pin("missing", True)
        titles = [(c["title"], c["pinned"]) for c in self.conversations.chats()]
        self.assertEqual(titles, [("a", True), ("b", False)])
        self.assertEqual([c["pinned"] for c in self.load().chats()], [True, False])  # kept
        self.conversations.pin(first, False)
        self.assertEqual([c["id"] for c in self.conversations.chats()], [second, first])
        self.conversations.pin(second, True)
        self.conversations.delete(second)
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()), [f"{first}.jsonl"])


class ServerTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "stewart.sock"
        for patcher in (mock.patch.dict("os.environ", STEWART_SOCKET=str(self.path)),
                        mock.patch.object(api.events, "_subscribers", []), mock.patch.object(api, "request_handlers", [])):
            patcher.start()
            self.addCleanup(patcher.stop)
        Server(assistant).start()
        self.connection = socket.socket(socket.AF_UNIX)
        self.connection.settimeout(5)
        self.addCleanup(self.connection.close)
        for _ in range(100):
            try:
                self.connection.connect(str(self.path))
                break
            except OSError:
                time.sleep(0.02)
        self.lines = self.connection.makefile("r", encoding="utf-8")
        self.addCleanup(self.lines.close)
        self.greeting = [self.receive() for _ in range(3)]

    def receive(self):
        return json.loads(self.lines.readline())

    def send(self, **message):
        self.connection.sendall(json.dumps(message).encode() + b"\n")

    def messages(self, count):
        """The next `count` messages, whatever else is sent between them."""
        found = []
        while len(found) < count:
            event = self.receive()
            if event["type"] == "message":
                found.append(event["message"])
        return found

    def test_greeting(self):
        self.assertEqual([event["type"] for event in self.greeting], ["status", "chats", "chat"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_command(self):
        future = Future()
        with mock.patch.object(assistant, "do", return_value=future), mock.patch.object(api, "say"):
            self.send(type="send", text="Открой телеграм.")
            user, running = self.messages(2)
            self.assertEqual((user["type"], user["text"]), ("user", "Открой телеграм."))
            self.assertEqual((running["name"], running["state"]), ("launch_app", "running"))
            future.set_exception(OSError("not installed"))
            failed, = self.messages(1)
        self.assertEqual((failed["id"], failed["state"], failed["output"]), (running["id"], "error", "not installed"))

    def test_unmatched(self):
        with mock.patch.dict(api.config["settings"], {"react-no-command": False}):
            self.send(type="send", text="абракадабра")
            self.assertEqual([m["type"] for m in self.messages(2)], ["user", "unmatched"])

    def test_quit(self):
        with mock.patch("app.app.os.kill") as kill:
            self.send(type="quit")
            for _ in range(200):
                if kill.called:
                    break
                time.sleep(0.01)
        kill.assert_called_once()

    def test_status_is_merged(self):
        api.events.publish("status", speaking=True)
        status = self.receive()
        self.assertEqual((status["speaking"], status["mic"]), (True, "off"))

    def test_second_server_leaves_the_first_alone(self):
        Server(assistant).start()
        time.sleep(0.2)
        self.send(type="new_chat")
        self.assertEqual(self.receive()["type"], "chat")

    def settings(self, **message):
        """The answer to `message`, with the announcements of changed settings before it."""
        self.send(**message)
        changed = []
        while (event := self.receive())["type"] != "settings":
            changed.append((event["key"], event["value"]))
        return event, changed

    def test_settings(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(api.config["settings"]), \
                mock.patch.object(config, "USER_CONFIG_DIR", Path(directory)), \
                mock.patch.object(settings, "USER_CONFIG_DIR", Path(directory)):
            shutil.copy(USER_CONFIG_DIR / "config.yaml", directory)
            self.settings(type="settings")
            live, changed = self.settings(type="set", key="settings.inactivity-threshold", value=77)
            self.assertEqual(api.config["settings"]["inactivity-threshold"], 77)
            self.assertEqual((changed, live["restart"]), ([("settings.inactivity-threshold", 77)], False))
            refused, changed = self.settings(type="set", key="settings.inactivity-threshold", value=-1)
            self.assertEqual((refused["values"]["settings.inactivity-threshold"], changed), (77, []))
            self.assertIn("between", refused["error"])
            early = api.config["settings"]["early-execution"]
            waiting, changed = self.settings(type="set", key="settings.early-execution", value=not early)
            self.assertEqual((waiting["restart"], changed, api.config["settings"]["early-execution"]), (True, [], early))
            back, _ = self.settings(type="set", key="settings.early-execution", value=early)
            self.assertFalse(back["restart"])

    def test_restart(self):
        with mock.patch("app.app.os.execv") as execv, mock.patch.dict("os.environ"):
            self.send(type="restart")
            self.settings(type="settings")
            self.assertEqual(os.environ["STEWART_CHAT"], api.conversations.current)
        self.assertEqual(execv.call_args.args[1][1:], sys.orig_argv[1:])

    def test_bad_request(self):
        self.send(type="open_chat")
        self.send(type="new_chat")
        self.assertEqual(self.receive()["type"], "chat")


class Typed(unittest.TestCase):
    """Requests written in the desktop app."""

    def test_passed_as_written(self):
        handler = mock.Mock(return_value=True)
        with mock.patch.object(api, "request_handlers", [handler]):
            assistant.handle("Напиши в файл:\n  стюарт = 1", typed=True)
        self.assertEqual(handler.call_args.args, ("Напиши в файл:\n  стюарт = 1",))
        self.assertTrue(handler.call_args.kwargs["typed"])

    def test_answer_is_shown_but_not_spoken(self):
        actions, _ = load_antigravity()
        session = mock.Mock(conversation="c1", ask=mock.Mock(return_value="**4**"))
        with mock.patch.object(actions, "_session", session), mock.patch.object(api, "say") as say:
            actions._answer(actions.Turn("2+2", api.conversations.current, typed=True))
            say.assert_not_called()
            self.assertEqual(api.conversations.messages[-1]["text"], "**4**")
            self.assertTrue(session.ask.call_args.args[0].startswith("(typed) "))
            actions._answer(actions.Turn("2+2", api.conversations.current))
            say.assert_called_once()

    def test_feeling_goes_to_the_face_and_is_not_said(self):
        actions, _ = load_antigravity()
        session = mock.Mock(conversation="c1")
        with mock.patch.object(actions, "_session", session), mock.patch.object(api, "say") as say:
            chat = api.conversations.current
            for answer, said in (("<warm> Рад помочь.", mock.call("Рад помочь.", cache=False, ended=actions._ended, chat=chat, feeling="warm")),
                                 ("<br> Вот.", mock.call("<br> Вот.", cache=False, ended=actions._ended, chat=chat)),
                                 ("Готово.", mock.call("Готово.", cache=False, ended=actions._ended, chat=chat))):
                session.ask.return_value = answer
                actions._answer(actions.Turn("спасибо", api.conversations.current))
                self.assertEqual(say.call_args, said)
            session.ask.side_effect = actions.SessionError("no answer")
            actions._answer(actions.Turn("спасибо", api.conversations.current))
            self.assertEqual(say.call_args.kwargs["feeling"], "deflated")
            session.ask.side_effect, session.ask.return_value = None, "<curious> А **зачем**?"
            actions._answer(actions.Turn("спасибо", api.conversations.current, typed=True))
        message = api.conversations.messages[-1]
        self.assertEqual((message["text"], message["feeling"]), ("А **зачем**?", "curious"))

    def test_traced(self):
        actions, _ = load_antigravity()
        session = mock.Mock(conversation="c1", ask=mock.Mock(return_value="-"))
        handler = lambda request, **kwargs: actions.take_request(request, **kwargs)
        with mock.patch.object(actions, "_session", session), mock.patch.object(api, "request_handlers", [handler]), \
                mock.patch.object(actions, "_requests", Inline()), \
                mock.patch.dict(actions.settings, {"without-wake-word": True}):
            assistant.handle("щука открой телеграм")
        trace = api.conversations.messages[-1]["trace"]
        self.assertEqual((trace["route"], trace["why"], trace["unaccounted"], trace["commands"]),
                         ("agent", "not understood", ["щука"], ["открой телеграм"]))
        self.assertTrue("щука открой телеграм" in trace["sent"] and trace["silent"] and "answered" in trace)
        self.assertIn("build", trace)

    def test_commands_traced(self):
        with mock.patch.object(assistant, "do"), mock.patch.object(api, "say"):
            assistant.handle("открой телеграм")
        request = next(m for m in reversed(api.conversations.messages) if m["type"] == "user")
        self.assertEqual((request["trace"]["route"], request["trace"]["unaccounted"]), ("commands", []))

    def test_model(self):
        actions, _ = load_antigravity()
        session = mock.Mock(conversation="c1")
        with mock.patch.object(actions, "_session", session), mock.patch.object(actions, "_configure"), \
                mock.patch.dict(actions.settings, {"model": "new"}), \
                mock.patch.object(actions, "_requests", Inline()):
            actions._on_setting(api.Event("setting", {"key": "audio.tts.speed", "value": 1}))
            session.start.assert_not_called()
            actions._on_setting(api.Event("setting", {"key": "plugins.antigravity.model", "value": "new"}))
        session.start.assert_called_once()
        self.assertEqual((session.command[-1], session.conversation), ("new", "c1"))


class Listening(unittest.TestCase):
    def test_speech_heard_so_far(self):
        partials = iter(["", "открой", "открой", "открой телеграм"])

        def listen(_):
            partial = next(partials, None)
            if partial is None:
                assistant.running = False
                stt.partial.return_value = ""
                return ["открой телеграм"]
            stt.partial.return_value = partial
            return []
        stt = mock.Mock(backend="vosk", listen=listen, hearing=False, transcribing=False)
        events = []
        with mock.patch.object(api.events, "_subscribers", [events.append]), mock.patch.object(assistant, "stt", stt), \
                mock.patch.object(assistant, "heard"), mock.patch.object(assistant, "running", True, create=True), \
                mock.patch.object(assistant, "last_time", time.time(), create=True):
            assistant.listen_until_asleep()
        self.assertEqual([e.details for e in events if e.type == "status"], [{"mic": "listening"}])
        self.assertEqual([e.details["text"] for e in events if e.type == "partial"], ["открой", "открой телеграм", ""])

    def test_waits_for_what_is_being_transcribed(self):
        """What was said next is added to the request, however long its transcript takes, instead of following it."""
        def listen(_):
            step = next(steps)
            stt.transcribing = 0 < step < 100
            if step == 110:
                assistant.running = False
            return {0: ["что у меня"], 100: ["на почте"]}.get(step, [])
        steps = iter(range(200))
        stt = mock.Mock(backend="parakeet", listen=listen, hearing=True, partial=lambda: "")
        with mock.patch.object(assistant, "stt", stt), mock.patch.object(assistant, "heard") as heard, \
                mock.patch.object(assistant, "running", True, create=True), \
                mock.patch.object(assistant, "_show_voice"), \
                mock.patch.dict(assistant.config["settings"], {"patience": 0.2}), \
                mock.patch("app.patience.MAX_NOISE", 0), \
                mock.patch.object(assistant, "last_time", time.time(), create=True):
            assistant.listen_until_asleep()
        self.assertEqual([call.args[0] for call in heard.call_args_list], ["что у меня на почте"])

    def test_voice_is_shown_until_it_ends(self):
        tone = (np.sin(np.arange(1024) * 2 * np.pi * 500 / 16000) * 8000).astype(np.int16)
        events = []
        with mock.patch.object(api.events, "_subscribers", [events.append]):
            for data, speaking in ((tone, False), (tone, True), (tone // 8, True), (tone, False), (tone, False)):
                assistant._show_voice(data.tobytes(), speaking)
        loud, quiet, over = [e.details["bands"] for e in events]
        self.assertEqual(max(loud), loud[1])  # 500 Hz is in the second band
        self.assertTrue(loud[1] > quiet[1] > 0, (loud, quiet))
        self.assertEqual(over, [])


class AgentProgress(unittest.TestCase):
    def setUp(self):
        self.actions, _ = load_antigravity()
        self.events = []
        patcher = mock.patch.object(api.events, "_subscribers", [lambda event: self.events.append(event)])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.progress = self.actions._Progress(api.conversations.current)

    def tool(self, state, **info):
        self.progress.step({"step_type": "tool", "state": state, "step_index": 2, "tool_info": {
            "name": "run_command", "parameters": {"CommandLine": "ls"}, **info}})
        return api.conversations.messages[-1]

    def streamed(self):
        return [e.details["text"] for e in self.events if e.type == "stream"]

    def test_command(self):
        self.assertEqual(self.tool("ACTIVE")["state"], "running")
        message = self.tool("DONE", output="a\r\nb\r\n")
        self.assertEqual((message["title"], message["state"], message["output"]), ("ls", "done", "a\nb\n"))

    def test_exit_code(self):
        for output, shown in (("Command exited with code 0.\n\nCommand output:\nhi\n", ("done", "hi\n")),
                              ("Command exited with code 0.\n\nNo output from the command.", ("done", "")),
                              ("Command exited with code 2.\n\nCommand output:\nno such file\n", ("error", "no such file\n"))):
            message = self.tool("DONE", output=output)
            self.assertEqual((message["state"], message["output"]), shown)

    def test_failed_and_stopped(self):
        self.assertEqual(self.tool("DONE", error={"message": "denied"})["output"], "denied")
        message = self.tool("ACTIVE")
        self.progress.end()
        self.assertEqual(message["state"], "stopped")

    def test_stream(self):
        for text in ("Го", "тово"):
            self.progress.step({"step_type": "agent_response", "state": "ACTIVE", "text_delta": text})
        self.assertEqual(self.streamed(), ["Го", "Готово"])

    def test_feeling_is_not_streamed(self):
        for text in ("<wa", "rm> Рад", " помочь"):
            self.progress.step({"step_type": "agent_response", "state": "ACTIVE", "text_delta": text})
        self.assertEqual(self.streamed(), ["Рад", "Рад помочь"])

    def test_overheard_speech_is_not_streamed(self):
        self.progress.step({"step_type": "agent_response", "state": "DONE", "text_delta": "-"})
        self.assertEqual(self.streamed(), [])
