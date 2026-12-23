"""Cutting utterances out of the microphone's sound."""
import threading
import unittest

from audio.input import utterances as utterances_module
from audio.input.utterances import Utterances

CHUNK = bytes(2 * 1600)  # 0.1 s


class Hearing(unittest.TestCase):
    """The transcript in these tests is how long the sound given to be transcribed was."""

    def setUp(self):
        self.jobs = []
        self.go_on = threading.Event()
        self.go_on.set()

    def transcribe(self, pcm):
        self.go_on.wait(5)
        seconds = len(pcm) / 32000
        self.jobs.append(seconds)
        return f"{seconds:.1f}"

    def utterances(self, partials=True):
        result = Utterances(self.transcribe, pause=0.6, shortest=0.25, partials=partials)
        self.addCleanup(result._worker.shutdown)
        return result

    def hear(self, utterances, sound):
        """`sound` has a character per 0.1 s: "x" for speech, "." for silence. Returns the texts and when they came."""
        texts = []
        for i, char in enumerate(sound):
            texts += [(text, i) for text in utterances.hear(CHUNK, char == "x")]
            utterances._worker.submit(lambda: None).result()  # the transcript in progress is ready by the next piece
        return texts

    def test_utterance(self):
        # 0.4 s from before the speech, the speech, and the silence after which it was transcribed
        self.assertEqual(self.hear(self.utterances(), ".....xxxxx..........")[0], ("1.1", 15))

    def test_pause_inside(self):
        texts = self.hear(self.utterances(), "xxxx....xxxx..........")
        self.assertEqual([text for text, _ in texts], ["1.4"])

    def test_two(self):
        self.assertEqual(len(self.hear(self.utterances(), "xxxx........xxxx........")), 2)

    def test_noise_is_too_short(self):
        self.assertEqual(self.hear(self.utterances(), "..xx............"), [])

    def test_very_long(self):
        texts = self.hear(self.utterances(), "x" * 250 + "." * 10)
        self.assertEqual(len(texts), 2)
        self.assertLessEqual(max(self.jobs), utterances_module.LONGEST + 0.1)

    def test_transcribed_before_the_pause_ends(self):
        utterances = self.utterances()
        self.assertEqual(self.hear(utterances, "xxxx..."), [])
        self.assertTrue(utterances.partial)
        self.assertTrue(utterances.hearing)
        before = len(self.jobs)
        self.assertEqual(len(self.hear(utterances, "....")), 1)
        self.assertEqual(len(self.jobs), before)
        self.assertEqual((utterances.partial, utterances.hearing), ("", False))

    def test_without_partials(self):
        utterances = self.utterances(partials=False)
        self.assertEqual(self.hear(utterances, "xxxxxxxxxx"), [])
        self.assertEqual((self.jobs, utterances.partial), ([], None))
        self.assertEqual(self.hear(utterances, ".........."), [("1.2", 5)])
        self.assertEqual(len(self.jobs), 1)  # once the user fell silent

    def test_slow_transcript_is_waited_for_and_dropped_by_a_reset(self):
        utterances = self.utterances()
        self.go_on.clear()
        for char in "xxxx" + "." * 10:
            self.assertEqual(utterances.hear(CHUNK, char == "x"), [])
        self.assertTrue(utterances.hearing)
        self.assertTrue(utterances.transcribing)
        utterances.reset()
        self.assertFalse(utterances.transcribing)
        self.go_on.set()
        self.assertEqual(self.hear(utterances, "..."), [])
        self.assertFalse(utterances.hearing)

    def test_failure(self):
        utterances = Utterances(lambda _: 1 / 0, pause=0.6, shortest=0.25)
        self.addCleanup(utterances._worker.shutdown)
        with self.assertLogs("stt", "ERROR"):
            self.assertEqual(self.hear(utterances, "xxxx........"), [])
