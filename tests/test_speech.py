"""Speaking: holding, queuing and caching speech."""
import threading
import unittest
from unittest import mock

import numpy as np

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

    def test_said_in_order(self):
        speech = api.speech
        started, finish, heard = threading.Event(), threading.Event(), []

        def play(text, *_, **__):
            if text == "1":
                started.set()
                finish.wait(5)
            heard.append(text)

        with mock.patch.object(speech.tts, "enabled", True), mock.patch.object(speech.tts, "say", play), \
                mock.patch.dict(speech.config["audio"]["tts"], {"enable-caching": False}):
            for text in "12345":
                speech.say(text)
            self.assertTrue(started.wait(5))
            finish.set()
            speech.say_sync("6")
        self.assertEqual(heard, list("123456"))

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

    def test_loudness_is_shown(self):
        rate = 24000
        tone = np.sin(np.arange(rate) * 2 * np.pi * 200 / rate).astype(np.float32)
        tone[rate // 2:] *= 0.25
        events = []
        with mock.patch.object(api.events, "_subscribers", [events.append]):
            api.speech._show_loudness(tone, rate)
            self.assertEqual(events, [])  # not Stewart's speech
            with mock.patch.object(api.speech, "is_speaking", True):
                api.speech._show_loudness(tone[:, None], rate)
                api.speech._show_loudness(np.zeros(100, np.float32), rate)
        loud, silent = [event.details["levels"] for event in events]
        self.assertEqual((len(loud), loud[0], loud[-1]), (25, 1.0, 0.25))
        self.assertEqual(silent, [0.0])
