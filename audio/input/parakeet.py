"""
English and Russian speech recognition with NVIDIA Parakeet TDT 0.6B v3 (https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)
on the CPU, through onnx-asr like GigaAM. It knows 25 European languages and finds which one is spoken by itself.

It takes whole utterances, about 0.25 s each, which utterances.Utterances cuts out. Its slips, such as "Stuart" for the wake
word, go through Whisper's corrector.
"""
import contextlib
import hashlib
import logging
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np

from audio.input import gigaam
from audio.input.corrector import WhisperVoiceCorrector
from utils.constants import USER_CACHE_DIR

log = logging.getLogger("stt")

MODEL = "nemo-parakeet-tdt-0.6b-v3"
REPO = "istupakov/parakeet-tdt-0.6b-v3-onnx"
SAMPLE_RATE = 16000
# Not onnxruntime's choice, which may be OpenVINO: that takes 8.6 GB for this model and 8 s to load it, the CPU 1.4 and 1.
PROVIDERS = ["CPUExecutionProvider"]


def _optimized(path: str) -> tuple:
    """
    (the directory of the model in `path` as onnxruntime optimizes it for this processor, onnxruntime's options for it).
    It is made once and kept in the cache, 650 MB, because it loads in a third of the time: Stewart loads the model
    whenever it is woken. If it cannot be made, it is the model itself.
    """
    import onnxruntime

    options = gigaam.session_options()
    processor = None
    with contextlib.suppress(OSError), open("/proc/cpuinfo", encoding="utf-8") as file:
        processor = [line for line in file.read().split("\n\n")[0].splitlines() if line.startswith(("model name", "flags"))]
    key = hashlib.sha256(f"{onnxruntime.__version__} {path} {processor}".encode()).hexdigest()[:16]
    kept = USER_CACHE_DIR / "parakeet"
    directory = kept / key
    if not directory.exists():
        temporary = None
        try:
            shutil.rmtree(kept, ignore_errors=True)  # that of another version
            kept.mkdir(parents=True)
            temporary = Path(tempfile.mkdtemp(dir=kept))
            for file in Path(path).iterdir():
                if file.name.endswith(".int8.onnx"):
                    making = gigaam.session_options()
                    making.log_severity_level = 3  # it warns that the result is for this processor only
                    making.optimized_model_filepath = str(temporary / file.name)
                    onnxruntime.InferenceSession(str(file), sess_options=making, providers=PROVIDERS)
                elif file.suffix in (".json", ".txt"):
                    shutil.copy(file, temporary)
            temporary.rename(directory)
        except Exception:
            log.exception("The speech recognition model could not be optimized, it will load slowly")
            if temporary:
                shutil.rmtree(temporary, ignore_errors=True)
            return path, options
    options.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_DISABLE_ALL  # it is done already
    return str(directory), options


class Parakeet:
    """Transcribes 16 kHz 16-bit mono PCM: parakeet(pcm) -> text. Loading raises what keeps the model from loading."""

    fast = True  # fast enough for partial transcripts

    def __init__(self, lang: str, downloading=lambda: None):
        """downloading() is called before the model (670 MB) is downloaded, the first time."""
        import onnx_asr
        from huggingface_hub import snapshot_download

        try:
            # Without asking the network whether the model changed. Only the files of the int8 model are downloaded.
            path = snapshot_download(REPO, local_files_only=True, allow_patterns=["*.int8.onnx", "config.json", "vocab.txt"])
            path, options = _optimized(path)
            model = onnx_asr.load_model(MODEL, path, quantization="int8", sess_options=options, providers=PROVIDERS)
        except Exception:
            log.info(f"Downloading {MODEL}")
            downloading()
            model = onnx_asr.load_model(MODEL, quantization="int8", sess_options=gigaam.session_options(),
                                        providers=PROVIDERS)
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
