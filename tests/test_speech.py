"""Speaking: holding, queuing and caching speech."""
import json
import threading
import unittest
from unittest import mock

import numpy as np

from audio.tts import TTS, playback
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

    def test_deaf_only_while_the_microphone_hears_it(self):
        speech = api.speech
        for echoes in (True, False):
            heard = []

            def play(*_, **__):
                heard.append(speech.deaf)  # the voice is still being made
                playback.on_start()
                heard.append(speech.deaf)

            with self.subTest(echoes), mock.patch.object(speech.tts, "enabled", True), \
                    mock.patch.object(speech.tts, "say", play), mock.patch.object(playback, "on_start", speech._sound_begins), \
                    mock.patch("api.speech.playback.reaches_microphone", return_value=echoes):
                speech.say_sync("раз", cache=False)
            self.assertEqual(heard, [False, echoes])
            self.assertFalse(speech.deaf)

    def test_nothing_is_played_in_silent_mode(self):
        ended = mock.Mock()
        with mock.patch.object(api.speech.tts, "enabled", False), mock.patch.object(api.speech, "_queued") as queued:
            api.speech.say("раз", ended=ended)
        queued.assert_not_called()
        ended.assert_called_once()

    def test_where_the_sound_goes(self):
        def sink(name, port=None, mute=False, **properties):
            return {"name": name, "mute": mute, "active_port": port and "used", "properties": properties,
                    "ports": [{"name": "other", "type": "Headphones"}, {"name": "used", "type": port}] if port else []}

        for output, reaches in ((sink("a", "Speaker"), True), (sink("a", "Headphones"), False),
                                (sink("a", "Headset"), False), (sink("a", "Speaker", mute=True), False),
                                (sink("a", **{"device.form_factor": "headphone"}), False), (sink("a"), True),
                                (sink("b", "Headphones"), True)):  # the one used is not known
            with self.subTest(output), mock.patch("audio.tts.playback.subprocess.run", side_effect=[
                    mock.Mock(stdout="a\n"), mock.Mock(stdout=json.dumps([output]))]):
                self.assertEqual(playback.reaches_microphone(), reaches)
        with mock.patch("audio.tts.playback.subprocess.run", side_effect=FileNotFoundError):
            self.assertTrue(playback.reaches_microphone())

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


class Engines(unittest.TestCase):
    def test_chosen(self):
        for lang, engine, sex, used in (("en", None, "m", ("linnet", "linnet-en-m1")), ("en", "linnet", "f", ("linnet", "linnet-en-f1")),
                                        ("en", "supertonic", "m", ("supertonic", "M1")), ("ru", "linnet", "m", ("silero", "eugene"))):
            tts = TTS({"audio": {"tts": {**({"engine": engine} if engine else {}), "en": {"sex": sex}, "ru": {"m": "eugene"}}}},
                      lang, load=False)
            with self.subTest(lang=lang, engine=engine):
                self.assertEqual((tts.engine, tts.default_voice), used)

    def test_linnet_plays_while_it_is_made(self):
        tts = TTS({}, "en", load=False)
        model = mock.Mock(sample_rate=1000)
        model.session.return_value.primed = lambda sentence: iter([np.ones(10, np.float32)] * 2)
        tts._other._model = model, "voice"
        with mock.patch("audio.tts.synthesis.playback.OutputStream") as stream, mock.patch("audio.tts.synthesis.write_wav") as write:
            tts.say("One. Two.", path="/tmp/x.wav")
        self.assertEqual([len(call.args[0]) for call in stream.return_value.write.call_args_list], [10, 10, 150, 10, 10])
        self.assertEqual(len(write.call_args.args[1]), 190)
