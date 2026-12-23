"""The speech recognizers and their fallbacks."""
import unittest
from unittest import mock

import faster_whisper
import faster_whisper.utils
import huggingface_hub
import onnx_asr

from audio.input import parakeet, recognition, whisper
from audio.input.recognition import STT


def stt(backend, load=None, resting=False):
    """An STT with no microphone and no Vosk model: `load` stands for loading the model of `backend`."""
    said = []
    config = {"audio": {"stt": {"backend": backend}}}
    with mock.patch.object(recognition.playback, "portaudio"), mock.patch.object(STT, "_initialize_audio_stream"), \
            mock.patch.object(recognition.VoskRecognizer, "_load_model", return_value=(mock.Mock(), False)), \
            mock.patch.object(recognition.VoskRecognizer, "create_new_recognizer"), \
            mock.patch.object(STT, "_load_whisper", side_effect=load), mock.patch.object(STT, "_load_parakeet", side_effect=load), \
            mock.patch.object(recognition.gigaam, "load", side_effect=load):
        result = STT("ru", config, lambda key, **values: said.append(key), resting=resting)
    return result, said


class Loading(unittest.TestCase):
    def test_whisper_that_cannot_be_loaded_is_said_and_vosk_listens(self):
        with self.assertLogs("stt", "ERROR") as logged:
            result, said = stt("whisper", OSError("no space left"))
        self.assertEqual((result.backend, said), ("vosk", ["stt_failed"]))
        self.assertIn("no space left", "\n".join(logged.output))

    def test_gigaam_too(self):
        with self.assertLogs("stt", "ERROR"):
            self.assertEqual(stt("gigaam", ImportError("onnx_asr"))[1], ["stt_failed"])

    def test_parakeet_too(self):
        with self.assertLogs("stt", "ERROR"):
            self.assertEqual(stt("parakeet", ImportError("onnx_asr"))[1], ["stt_failed"])
        result, said = stt("parakeet", lambda: mock.Mock(fast=True))
        self.assertEqual((result.backend, said, result.partial()), ("parakeet", [], ""))

    def test_loaded(self):
        transcriber = mock.Mock(fast=False)
        result, said = stt("whisper", lambda: transcriber)
        self.assertEqual((result.backend, said, result.partial()), ("whisper", [], None))

    def test_recognizer_of_each(self):
        transcriber = mock.Mock(fast=False)
        result, _ = stt("whisper", lambda: transcriber)
        self.assertIsInstance(result.recognizer, recognition.UtteranceRecognizer)
        result.set_command_vocabulary("manager", ("стюарт",))
        transcriber.set_vocabulary.assert_called_once_with("manager", ["стюарт"])
        result, _ = stt("vosk")
        self.assertIsInstance(result.recognizer, recognition.VoskRecognizer)
        result.set_command_vocabulary("manager", ("стюарт",))  # held to a grammar instead

    def test_unknown(self):
        with self.assertLogs("stt", "ERROR"):
            self.assertEqual(stt("whisper-cli")[0].backend, "vosk")


class WhisperVocabulary(unittest.TestCase):
    def test_told_the_wake_word_only(self):
        """The words of the commands crowd out the request, see ARCHITECTURE.md: they are for the corrector."""
        config = {"audio": {"stt": {"model": "small", "device": "cpu"}}}
        with mock.patch.object(faster_whisper.utils, "download_model"), \
                mock.patch.object(faster_whisper, "WhisperModel") as model:
            model.return_value.transcribe.return_value = ([mock.Mock(text=" Открой телеграмм.", words=[])], None)
            transcribe = whisper.Whisper("ru", config)
            transcribe.set_vocabulary(mock.Mock(get_all_vocabulary=lambda: {"открой", "телеграм"}), ["стюарт", "стюард"])
            self.assertEqual(transcribe(bytes(32000)), "открой телеграм")
        hints = model.return_value.transcribe.call_args.kwargs
        self.assertEqual((hints["initial_prompt"], hints.get("hotwords")), ("Стюарт.", None))


class ParakeetTranscripts(unittest.TestCase):
    def load(self, downloaded, transcript=""):
        def snapshot_download(repo, local_files_only=False, allow_patterns=None):
            if not downloaded or allow_patterns is None:  # only the int8 model is downloaded: the rest is missing
                raise OSError("not in the cache")
            return f"/models/{repo}"

        said = []
        model = mock.Mock()
        model.recognize.return_value = transcript
        with mock.patch.object(huggingface_hub, "snapshot_download", snapshot_download), \
                mock.patch.object(parakeet, "_optimized", lambda path: (path, None)), \
                mock.patch.object(onnx_asr, "load_model", return_value=model) as load_model:
            transcribe = parakeet.Parakeet("en", downloading=lambda: said.append("downloading"))
        return transcribe, said, load_model

    def test_downloaded_once(self):
        _, said, load_model = self.load(True)
        self.assertEqual((said, load_model.call_args.args[1]), ([], "/models/istupakov/parakeet-tdt-0.6b-v3-onnx"))
        _, said, load_model = self.load(False)
        self.assertEqual((said, load_model.call_args.args), (["downloading"], (parakeet.MODEL,)))

    def test_told_as_a_story(self):
        """Parakeet writes what follows the wake word as a story, with punctuation; Stewart takes commands."""
        transcribe, _, _ = self.load(True, "Dewart turned down the volume and opened Telegram.")
        transcribe.set_vocabulary(mock.Mock(get_all_vocabulary=lambda: {"turn", "down", "volume", "open", "telegram"}),
                                  ["stewart"])
        self.assertEqual(transcribe(bytes(32000)), "stewart turn down the volume and open telegram")
        transcribe._model.recognize.return_value = "Set a timer for twenty-five minutes."
        self.assertEqual(transcribe(bytes(32000)), "set a timer for twenty five minutes")


class Download(unittest.TestCase):
    def load(self, downloaded):
        def download_model(name, local_files_only=False):
            if local_files_only and not downloaded:
                raise OSError("not in the cache")
            return f"/models/{name}"

        said = []
        config = {"audio": {"stt": {"model": "small", "device": "cpu"}}}
        with mock.patch.object(faster_whisper.utils, "download_model", download_model), \
                mock.patch.object(faster_whisper, "WhisperModel") as model, mock.patch.object(whisper.Whisper, "__call__"):
            whisper.Whisper("en", config, downloading=said.append)
        return model.call_args.args[0], said

    def test_said_to_be_downloading(self):
        self.assertEqual(self.load(downloaded=False), ("/models/small.en", ["small.en"]))

    def test_from_the_cache(self):
        self.assertEqual(self.load(downloaded=True), ("/models/small.en", []))
