"""The key-value store and the cache directories."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import api.runtime
from api.runtime import Runtime


class Store(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.state = self.home / "state"
        for patch in (mock.patch.dict(os.environ, HOME=str(self.home)),
                      mock.patch.object(api.runtime, "USER_STATE_DIR", self.state)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_kept_in_the_state_directory(self):
        Runtime().write("timers", [1, 2])
        self.assertEqual(json.loads((self.state / "runtime.json").read_text()), {"timers": [1, 2]})
        self.assertEqual(Runtime().read("timers"), [1, 2])

    def test_deleted(self):
        store = Runtime()
        store.write("gone", None)
        store.delete("gone")
        self.assertEqual(Runtime().read("gone", "no"), "no")

    def test_old_file_moved(self):
        old = self.home / ".cache/stewart/runtime.json"
        old.parent.mkdir(parents=True)
        old.write_text(json.dumps({"conversation": "a", "tts:engine=x|да": "hash"}))
        store = Runtime()
        self.assertEqual(store.read("conversation"), "a")
        self.assertIsNone(store.read("tts:engine=x|да"))
        self.assertFalse(old.exists())

    def test_failed_write_keeps_the_file(self):
        store = Runtime()
        store.write("kept", 1)
        store.write("broken", object())
        self.assertEqual(json.loads((self.state / "runtime.json").read_text()), {"kept": 1})
        self.assertEqual([path.name for path in self.state.iterdir()], ["runtime.json"])


if __name__ == "__main__":
    unittest.main()
