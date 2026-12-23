"""Listening while Stewart sleeps, and what is not loaded then."""
import json
import threading
import time
import unittest
from unittest import mock

from api.speech import Speech
from audio.input import recognition
from audio.input.asleep import QUIET, SURE, Spotter
from tests.helpers import api
from tests.test_recognition import stt

SPEECH, SILENCE = b"\1\0" * 1024, bytes(2048)
CHUNK = 0.064  # seconds in each


class FakeVosk:
    """Hears `words`, one more with each chunk of speech."""

    def __init__(self, *words):
        self.words, self.fed = words, 0

    def Reset(self):
        self.fed = 0

    def AcceptWaveform(self, data):
        self.fed += data == SPEECH
        return False

    def PartialResult(self):
        return json.dumps({"partial": " ".join(self.words[:self.fed])})

    def FinalResult(self):
        return json.dumps({"text": " ".join(self.words[:self.fed])})


def spotter(*words):
    vosk = FakeVosk(*words)
    made = Spotter("ru", lambda data: float(data == SPEECH), ["стюарт"], {"открой", "стюарт"}, lambda lang, grammar: vosk)
    return made, vosk


class Spotting(unittest.TestCase):
    def test_name(self):
        made, _ = spotter("открой", "стюарт")
        heard = [made.hear(data) for data in [SILENCE] * 20 + [SPEECH] * (SURE + 1)]
        self.assertEqual(heard.index(True), len(heard) - 1)
        kept = made.take()
        self.assertEqual(kept.count(SPEECH), SURE + 1)
        self.assertIn(SILENCE, kept)  # the beginning of a word is not noticed at once
        self.assertEqual(made.take(), [])

    def test_name_said_last(self):
        made, _ = spotter("стюарт")
        heard = [made.hear(data) for data in [SPEECH] + [SILENCE] * int(QUIET / CHUNK + 2)]
        self.assertTrue(any(heard))

    def test_vosk_only_gets_speech(self):
        made, vosk = spotter("мама")
        vosk.AcceptWaveform = mock.Mock(return_value=False)
        for _ in range(50):
            self.assertFalse(made.hear(SILENCE))
        vosk.AcceptWaveform.assert_not_called()

    def test_knows_other_words(self):
        """Without them everything like the name would be taken for it."""
        grammars = []
        Spotter("ru", None, ["стюарт"], {"открой", "стюарт"}, lambda lang, grammar: grammars.append(json.loads(grammar)) or FakeVosk())
        for word in ("старт", "стандарт", "студент", "открой", "[unk]"):
            self.assertEqual(grammars[0].count(word), 1)
        self.assertGreater(grammars[0].count("стюарт"), 1)


class Sleeping(unittest.TestCase):
    def setUp(self):
        self.loads, self.may_load = [], threading.Event()
        self.transcript = "стюарт открой ютуб"

        def load():
            self.may_load.wait(5)
            self.loads.append(1)
            transcriber = mock.Mock(side_effect=lambda pcm: self.transcript, fast=True)
            return transcriber
        self.stt, _ = stt("parakeet", resting=True)
        self.stt._load_parakeet = load
        self.stt.voice = lambda data: float(data == SPEECH)
        self.stt.set_command_vocabulary(mock.Mock(get_all_vocabulary=lambda: {"открой"}), ["стюарт"])
        patcher = mock.patch.object(recognition.VoskRecognizer, "with_grammar", lambda lang, grammar: FakeVosk("стюарт"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def listen(self, chunks):
        return [text for data in chunks for text in self.stt.listen(data)]

    def wait(self, seconds=3):
        """What is given while nothing more is said."""
        until = time.time() + seconds
        while time.time() < until:
            if texts := self.listen([SILENCE]):
                return texts
            time.sleep(0.01)
        return []

    def test_nothing_is_loaded_until_the_name(self):
        self.stt.rest(lambda text: "стюарт" in text)
        self.assertEqual(self.listen([SILENCE] * 30), [])
        self.assertEqual((self.loads, self.stt._loading), ([], None))
        self.assertEqual(self.listen([SPEECH] * 10 + [SILENCE] * 12), [])  # said while the model loads
        self.may_load.set()
        self.assertEqual(self.wait(), ["стюарт открой ютуб"])
        self.stt.wake()
        self.assertIsInstance(self.stt.recognizer, recognition.UtteranceRecognizer)
        self.assertEqual(self.stt.partial(), "")  # with partial transcripts again
        self.assertEqual(len(self.loads), 1)

    def test_awake_from_the_start(self):
        """Restarted, it listens at once and transcribes once the model is there."""
        self.stt.wake()
        self.assertEqual(self.listen([SPEECH] * 10 + [SILENCE] * 12), [])
        self.may_load.set()
        self.assertEqual(self.wait(), ["стюарт открой ютуб"])
        self.assertTrue(self.stt.recognizer.utterances.partials)

    def test_something_like_the_name(self):
        """The model does not find the name: Stewart sleeps on, without the model."""
        self.transcript = "старт открой ютуб"
        self.may_load.set()
        self.stt.rest(lambda text: "стюарт" in text)
        self.assertEqual(self.listen([SPEECH] * 10 + [SILENCE] * 12) + self.wait(0.5), [])
        self.assertIsNone(self.stt.recognizer.awake)
        self.assertIsNone(self.stt._loading)

    def test_model_that_cannot_be_loaded(self):
        self.stt._load_parakeet = mock.Mock(side_effect=OSError("no space left"))
        self.stt.rest(lambda text: True)
        with self.assertLogs("stt", "ERROR"), mock.patch.object(recognition.VoskRecognizer, "__init__", return_value=None), \
                mock.patch.object(recognition.VoskRecognizer, "recognizer", "ready", create=True):
            self.listen([SPEECH] * 10)
            for _ in range(200):
                if self.stt.backend == "vosk":
                    break
                time.sleep(0.01)
        self.assertIsInstance(self.stt.recognizer, recognition.VoskRecognizer)

    def test_vosk_listens_on(self):
        result, _ = stt("vosk")
        recognizer = result.recognizer
        result.rest(lambda text: True)
        result.wake()
        self.assertIs(result.recognizer, recognizer)


class Voice(unittest.TestCase):
    def speech(self, resting, enabled=True):
        with mock.patch.dict(api.config["audio"]["tts"], {"enable": enabled}), \
                mock.patch("audio.tts.silero.SileroTTS._init_pipeline") as load, \
                mock.patch("audio.tts.synthesis.playback.prepare") as prepare:
            speech = Speech(api.config, "ru", api.runtime, mock.Mock(), mock.Mock(), resting=resting)
            time.sleep(0.05)
            return speech, load.called, prepare.called

    def test_loaded_unless_silent_or_asleep(self):
        self.assertEqual(self.speech(resting=False)[1:], (True, True))
        self.assertEqual(self.speech(resting=True)[1:], (False, False))
        self.assertEqual(self.speech(resting=False, enabled=False)[1:], (False, False))

    def test_silent_says_nothing_and_loads_nothing(self):
        speech, *_ = self.speech(resting=False, enabled=False)
        with mock.patch("audio.tts.silero.SileroTTS._init_pipeline") as load, mock.patch("api.speech.play_audio") as play:
            speech.say_sync("Готово, сэр.")
            speech.say("Готово, сэр.")
            speech.wake()
            time.sleep(0.05)
        self.assertFalse(load.called or play.called)
        self.assertEqual(speech.last_spoken, "Готово, сэр.")  # it is shown

    def test_let_go_of_asleep(self):
        speech, *_ = self.speech(resting=False)
        speech.tts._other._model = "model"
        with mock.patch("api.speech.KEPT", 0.05):
            time.sleep(0.1)
            self.assertTrue(speech.tts.loaded)  # awake
            speech.rest()
            time.sleep(0.3)
        self.assertFalse(speech.tts.loaded)
