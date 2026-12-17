"""
English and Russian speech recognition with NVIDIA Parakeet TDT 0.6B v3 (https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)
on the CPU, through onnx-asr like GigaAM. It knows 25 European languages and finds which one is spoken by itself.

It takes whole utterances, about 0.25 s each, which utterances.Utterances cuts out. Its slips, such as "Stuart" for the wake
word, go through Whisper's corrector.
"""
import logging
import re

import numpy as np

from audio.input import gigaam
from audio.input.corrector import WhisperVoiceCorrector

log = logging.getLogger("stt")

MODEL = "nemo-parakeet-tdt-0.6b-v3"
REPO = "istupakov/parakeet-tdt-0.6b-v3-onnx"
SAMPLE_RATE = 16000


class Parakeet:
    """Transcribes 16 kHz 16-bit mono PCM: parakeet(pcm) -> text. Loading raises what keeps the model from loading."""

    fast = True  # fast enough for partial transcripts

    def __init__(self, lang: str, downloading=lambda: None):
        """downloading() is called before the model (670 MB) is downloaded, the first time."""
        import onnx_asr
        from huggingface_hub import snapshot_download

        # Not with providers=["CPUExecutionProvider"] as GigaAM: then it transcribes nothing.
        options = gigaam.session_options()
        try:
            # Without asking the network whether the model changed. Only the files of the int8 model are downloaded.
            path = snapshot_download(REPO, local_files_only=True, allow_patterns=["*.int8.onnx", "config.json", "vocab.txt"])
            model = onnx_asr.load_model(MODEL, path, quantization="int8", sess_options=options)
        except Exception:
            log.info(f"Downloading {MODEL}")
            downloading()
            model = onnx_asr.load_model(MODEL, quantization="int8", sess_options=options)
        self._model = model
        self.corrector = WhisperVoiceCorrector(lang=lang)
        self(bytes(SAMPLE_RATE * 2))  # the first run is slower
        log.info(f"{MODEL} is ready")

    def set_vocabulary(self, manager, triggers):
        """The corrector is told the words of the commands and the wake words; the model takes no hints."""
        self.corrector.set_vocabulary(manager.get_all_vocabulary(), triggers=triggers)

    def __call__(self, pcm: bytes) -> str:
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        text = self._model.recognize(audio, sample_rate=SAMPLE_RATE).replace("<unk>", "")  # a sound it has no letter for
        # "Set a timer for twenty-five minutes." -> "set a timer for twenty five minutes"
        text = " ".join(re.sub(r"[^\w\s']", " ", text).replace("'", "").lower().split())
        if not text:
            return ""
        corrected = self.corrector.correct(text)
        if corrected != text:
            log.info(f"Parakeet transcript corrected: '{text}' -> '{corrected}'")
        return corrected
