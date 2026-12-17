"""The phone app: pairing, commands, alarms and its server."""
import json
import socket
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from app.server import Server
from tests.helpers import api, assistant
from utils import phone


def temporary_files(test):
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    root = Path(directory.name)
    for patcher in (mock.patch.object(phone, "TOKEN", root / "config" / "phone.json"),
                    mock.patch.object(phone, "STATE", root / "state" / "phone.json"),
                    mock.patch.object(phone, "_poke"), mock.patch.object(phone, "CONFIRM_WITHIN", 0)):
        patcher.start()
        test.addCleanup(patcher.stop)
    return root


class PhoneStateTest(unittest.TestCase):
    def setUp(self):
        temporary_files(self)

    def test_when(self):
        now = datetime(2026, 12, 15, 22, 0)
        self.assertEqual(datetime.fromtimestamp(phone.when("7:00", now)), datetime(2026, 12, 16, 7, 0))
        self.assertEqual(datetime.fromtimestamp(phone.when("23:15", now)), datetime(2026, 12, 15, 23, 15))
        self.assertEqual(datetime.fromtimestamp(phone.when("2026-12-20 06:30", now)), datetime(2026, 12, 20, 6, 30))
        for wrong in ("25:00", "7", "завтра"):
            with self.assertRaises(ValueError):
                phone.when(wrong, now)

    def test_duration(self):
        self.assertEqual([phone.duration(d) for d in ("10m", "90s", "1h30m")], [600, 90, 5400])
        with self.assertRaises(ValueError):
            phone.duration("ten")

    def test_commands_wait_until_confirmed(self):
        first = phone.alarm(1000.0, "Подъём")
        second = phone.notify("Привет")
        self.assertEqual([c["id"] for c in phone.pending()], [first["id"], second["id"]])
        phone.confirm(first["id"])
        self.assertEqual([c["id"] for c in phone.pending()], [second["id"]])

    def test_cancelled_alarms_are_not_sent(self):
        kept = phone.alarm(1000.0, kind="timer")
        phone.alarm(2000.0)
        phone.cancel(kind="alarm")
        self.assertEqual([c["command"] for c in phone.pending()], ["alarm", "cancel"])
        self.assertEqual(phone.pending()[0]["id"], kept["id"])
        self.assertEqual([a["alarm"] for a in phone.alarms()], [kept["alarm"]])

    def test_alarms_on_the_phone_and_on_their_way(self):
        phone.report([{"alarm": "a", "at": 3000.0, "label": "", "kind": "alarm"}])
        sent = phone.alarm(1000.0)
        self.assertEqual([(a["alarm"], a["on_phone"]) for a in phone.alarms()], [(sent["alarm"], False), ("a", True)])
        phone.cancel("a")
        self.assertEqual([a["alarm"] for a in phone.alarms()], [sent["alarm"]])

    def test_requests_run_once(self):
        self.assertTrue(phone.first_time("r1"))
        self.assertFalse(phone.first_time("r1"))

    def test_cli(self):
        with self.assertRaises(ValueError):
            phone.run(["alarm", "7:00"])  # not paired
        phone._new_token()
        self.assertEqual(phone.TOKEN.stat().st_mode & 0o777, 0o600)
        set_ = phone.run(["alarm", "7:00", "--label", "Подъём"])
        self.assertEqual((set_["command"], set_["label"], set_["at"][-5:]), ("alarm", "Подъём", "07:00"))
        self.assertFalse(set_["on_phone"])  # no phone confirmed it
        self.assertEqual(phone.run(["cancel", "timers"])["kind"], "timer")
        self.assertEqual(len(phone.run(["alarms"])), 1)
        with self.assertRaises(ValueError):
            phone.run(["ring"])

    def test_confirmed_by_the_phone(self):
        command = phone.notify("Привет")
        self.assertFalse(phone._wait_for_confirmation(command["id"], within=0))
        phone.confirm(command["id"])
        self.assertTrue(phone._wait_for_confirmation(command["id"], within=0))

    def test_link(self):
        link = phone.link({"ip": "100.1.2.3", "dns": "pc.tail.ts.net", "name": "pc"}, "abc")
        self.assertEqual(link, "stewart://pair?host=100.1.2.3&name=pc&dns=pc.tail.ts.net&port=47823&token=abc")


class PhoneServerTest(unittest.TestCase):
    def setUp(self):
        root = temporary_files(self)
        self.token = phone._new_token()
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        for patcher in (mock.patch.dict("os.environ", STEWART_SOCKET=str(root / "stewart.sock")),
                        mock.patch.object(phone, "PORT", self.port),
                        mock.patch.object(phone, "tailnet", return_value={"ip": "127.0.0.1", "dns": "", "name": "pc"}),
                        mock.patch.object(api.events, "_subscribers", []), mock.patch.object(api, "request_handlers", [])):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.server = Server(assistant)
        self.server.start()

    def connect(self, token=None):
        connection = socket.socket()
        connection.settimeout(5)
        self.addCleanup(connection.close)
        for _ in range(100):
            try:
                connection.connect(("127.0.0.1", self.port))
                break
            except OSError:
                time.sleep(0.02)
        self.connection = connection
        self.lines = connection.makefile("r", encoding="utf-8")
        self.addCleanup(self.lines.close)
        self.send(type="hello", token=token or self.token, device="d", name="phone", app="1")

    def send(self, **message):
        self.connection.sendall(json.dumps(message).encode() + b"\n")

    def receive(self):
        return json.loads(self.lines.readline())

    def until(self, kind):
        while True:
            message = self.receive()
            if message["type"] == kind:
                return message

    def test_wrong_token_is_denied(self):
        self.connect("wrong")
        self.assertEqual(self.receive(), {"type": "denied"})
        self.assertEqual(self.lines.readline(), "")

    def test_greeting_and_waiting_commands(self):
        command = phone.alarm(time.time() + 60, "Подъём")
        self.connect()
        greeting = [self.receive() for _ in range(5)]
        self.assertEqual([m["type"] for m in greeting], ["welcome", "status", "chats", "chat", "command"])
        self.assertEqual(greeting[0]["name"], "pc")
        self.assertEqual(greeting[4], command)
        self.send(type="ack", id=command["id"])
        self.send(type="ping")
        self.until("pong")
        self.assertEqual(phone.pending(), [])

    def test_new_commands_reach_a_connected_phone(self):
        self.connect()
        self.until("chat")
        command = phone.notify("Привет")
        self.server.handle({"type": "phone"})
        self.assertEqual(self.until("command"), command)

    def test_request_runs_once_and_is_from_the_phone(self):
        self.connect()
        self.until("chat")
        with mock.patch.dict(api.config["settings"], {"react-no-command": False}):
            acks, messages = 0, []
            for _ in range(2):
                self.send(type="send", id="r1", text="абракадабра", time=time.time())
            while acks < 2 or len(messages) < 2:  # in whatever order they come
                message = self.receive()
                if message["type"] == "ack":
                    self.assertEqual(message["id"], "r1")
                    acks += 1
                elif message["type"] == "message":
                    messages.append(message["message"])
            user, unmatched = messages
            self.assertEqual((user["type"], user["text"], user["via"]), ("user", "абракадабра", "phone"))
            self.assertEqual(unmatched["type"], "unmatched")
            self.send(type="ping")
            while (message := self.receive())["type"] != "pong":
                self.assertNotEqual(message.get("message", {}).get("type"), "user")  # not run again

    def test_alarms_reported(self):
        self.connect()
        self.until("chat")
        self.send(type="alarms", alarms=[{"alarm": "a", "at": 5.0, "label": "", "kind": "alarm"}])
        self.send(type="ping")
        self.until("pong")
        self.assertEqual([a["alarm"] for a in phone.alarms()], ["a"])

    def test_unpairing_drops_the_phone(self):
        self.connect()
        self.until("chat")
        self.server.handle({"type": "phone", "unpaired": True})
        with self.assertRaises((ConnectionError, ValueError)):
            while True:
                if not self.lines.readline():
                    raise ConnectionError
