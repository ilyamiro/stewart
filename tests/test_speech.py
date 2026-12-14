import threading
import unittest
from unittest import mock

from tests.helpers import api


class Speaking(unittest.TestCase):
    """`is_speaking` covers every sound, and sounds do not overlap."""

    def check(self, second):
        speech = api.speech
        started, finish, second_started = threading.Event(), threading.Event(), threading.Event()
        heard = []

        def play(text, *_, **__):
            if text == "long":
                started.set()
                finish.wait(5)
            else:
                second_started.set()
            heard.append((text, speech.is_speaking))

        with mock.patch.object(speech.tts, "enabled", True), mock.patch("api.speech.play_audio", play), \
                mock.patch.object(speech.tts, "say", play), \
                mock.patch.dict(speech.config["audio"]["tts"], {"enable-caching": False}):
            speech.say("long")
            self.assertTrue(started.wait(5))
            other = threading.Thread(target=second, args=("short",))
            other.start()
            self.assertFalse(second_started.wait(0.2), "overlaps the speech in progress")
            self.assertTrue(speech.is_speaking)
            finish.set()
            other.join(5)
        self.assertEqual(heard, [("long", True), ("short", True)])
        self.assertFalse(speech.is_speaking)

    def test_say_sync(self):
        self.check(api.speech.say_sync)

    def test_play_sound(self):
        self.check(api.speech.play_sound)

    def test_speed(self):
        tts = api.config["audio"]["tts"]
        with mock.patch.object(api.speech, "tts"), mock.patch.dict(tts, {"speed": 1.0}):
            changed = api.Event("setting", {"key": "audio.tts.speed", "value": 1.0})
            api.speech._on_setting(changed)
            usual = api.speech._cache_key("Да", 94, None)
            tts["speed"] = 1.5
            api.speech._on_setting(changed)
            self.assertEqual(api.speech.tts.speed, 1.5)
            self.assertNotEqual(api.speech._cache_key("Да", 94, None), usual)
            self.assertNotIn("speed", usual)  # phrases kept on disk before remain in use
