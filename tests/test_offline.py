"""`stewart --settings`: the app's requests while Stewart is not running."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from utils import offline


class OfflineTest(unittest.TestCase):
    """What the desktop app is told of the saved conversations while Stewart is not running."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name) / "conversations"

    def write(self, chat, *messages):
        self.directory.mkdir(exist_ok=True)
        (self.directory / f"{chat}.jsonl").write_text("".join(json.dumps({"chat": chat, **m}) + "\n" for m in messages))

    def ask(self, *messages) -> list:
        lines = "".join(json.dumps(m) + "\n" for m in messages)
        with mock.patch("sys.stdin", io.StringIO(lines)), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            offline.serve(self.directory)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def chats(self) -> list:
        return self.ask({"type": "chats"})[0]["chats"]

    def test_none(self):
        self.assertEqual(self.ask({"type": "chats"}, {"type": "open_chat", "id": "missing"}),
                         [{"type": "chats", "chats": []}, {"type": "chat", "id": "missing", "messages": []}])

    def test_chats(self):
        self.write("old", {"id": "1", "type": "assistant", "text": "hello", "time": 1},
                   {"id": "2", "type": "user", "text": "открой  файлы", "time": 2.5},
                   {"id": "3", "type": "user", "text": "b", "time": 4.5})
        self.write("late", {"id": "1", "type": "user", "text": "x" * 70, "time": 9.5})
        self.write("unasked", {"id": "1", "type": "assistant", "text": "hello", "time": 10})
        self.assertEqual(self.chats(), [
            {"id": "late", "title": "x" * 60 + "…", "time": 9.5, "pinned": False},
            {"id": "old", "title": "открой файлы", "time": 4.5, "pinned": False}])

    def test_pin_and_delete(self):
        self.write("old", {"id": "1", "type": "user", "text": "a", "time": 1})
        self.write("late", {"id": "1", "type": "user", "text": "b", "time": 2})
        answers = self.ask({"type": "pin_chat", "id": "old", "pinned": True},
                           {"type": "pin_chat", "id": "missing", "pinned": True})
        self.assertEqual(len(answers), 1)
        self.assertEqual([(c["id"], c["pinned"]) for c in answers[0]["chats"]], [("old", True), ("late", False)])
        self.assertEqual([c["id"] for c in self.chats()], ["old", "late"])  # kept

        self.ask({"type": "pin_chat", "id": "old", "pinned": False})
        self.assertEqual([c["id"] for c in self.chats()], ["late", "old"])

        answers = self.ask({"type": "pin_chat", "id": "late", "pinned": True}, {"type": "delete_chat", "id": "../late"},
                           {"type": "delete_chat", "id": "late"})
        self.assertEqual([c["id"] for c in answers[-1]["chats"]], ["old"])
        self.assertFalse((self.directory / "late.jsonl").exists())
        self.assertFalse((self.directory / "pinned.json").exists())

    def test_messages(self):
        self.directory.mkdir()
        (self.directory / "chat.jsonl").write_text(
            '{"id":"0","chat":"chat","type":"user","text":"a","time":1}\n{"id":"1","type":"tool","state":"running"}\n'
            '{"id":"2","type":"tool","state":"running"}\n{"id":"1","type":"tool","state":"done"}\n{"id":"3","ty')
        messages = self.ask({"type": "open_chat", "id": "chat"})[0]["messages"]
        self.assertEqual([(m["id"], m.get("state")) for m in messages], [("0", None), ("1", "done"), ("2", "stopped")])

    def test_last_messages(self):
        self.write("long", {"id": "u", "type": "user", "text": "a", "time": 1}, *({"id": str(i), "type": "assistant"} for i in range(250)))
        messages = self.ask({"type": "open_chat", "id": "long"})[0]["messages"]
        self.assertEqual((len(messages), messages[-1]["id"]), (200, "249"))

    def test_goes_on_after_a_bad_line(self):
        with mock.patch("sys.stderr", io.StringIO()):
            answers = self.ask({"type": "pin_chat"}, {"type": "chats"})
        self.assertEqual(answers, [{"type": "chats", "chats": []}])

    def test_settings(self):
        with mock.patch.object(offline.settings, "respond", return_value={"values": {}}) as respond:
            self.assertEqual(self.ask({"type": "settings"}), [{"type": "settings", "values": {}}])
        respond.assert_called_once_with({"type": "settings"})


if __name__ == "__main__":
    unittest.main()
