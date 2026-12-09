import logging
import os
import re
import threading
from importlib import import_module
from typing import Iterable, Optional

import numpy as np

KPipeline = None

# Set once torch has been imported/warmed on the main thread (by the STT loader) or when voice input
# is not used. Kokoro's heavy torch/transformers import waits for it: running them concurrently with the
# first TorchScript/BLAS use crashes the process (SIGFPE/SIGSEGV in libopenblas sgemm).
TORCH_READY = threading.Event()

from audio.tts import playback
from audio.tts.playback import play_audio  # also imported from here by main.py and api/speech.py
from utils import torch_threads
from utils.constants import TTS_CACHE_DIR

log = logging.getLogger("tts")

# Mapping Stewart language codes to Kokoro language codes
# Kokoro supports:
#   'a': American English, 'b': British English,
#   'e': Spanish, 'f': French, 'h': Hindi,
#   'i': Italian, 'j': Japanese, 'p': Portuguese, 'z': Chinese
LANGUAGE_CODES = {
    "en": "a",
    "en_us": "a",
    "en_gb": "b",
    "es": "e",
    "fr": "f",
    "hi": "h",
    "it": "i",
    "ja": "j",
    "pt": "p",
    "zh": "z",
}


KOKORO_REPO = "hexgrad/Kokoro-82M"
# Silence Kokoro leaves between the sentences of one text.
KOKORO_SENTENCE_GAP = 0.32
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str) -> list:
    return [s for s in SENTENCE_END.split(text.strip()) if s.strip()]


def join_sentences(sentence_audio: Iterable[np.ndarray], rate: int, gap: float,
                   threshold: float = 0.01, margin: float = 0.03):
    """
    Joins sentences synthesized one at a time so that they sound like one text: an engine pads a sentence
    synthesized on its own with more (Kokoro) or less (Silero) silence than it leaves between the sentences
    of a text, so the silence at each joint becomes `gap` seconds. Yields each sentence as soon as it is
    ready; the lead-in of the first and the tail of the last are kept as synthesized.
    """
    keep = int(margin * rate)
    tail = None
    for audio in sentence_audio:
        loud = np.flatnonzero(np.abs(audio) > threshold)
        if not len(loud):
            continue
        start = 0 if tail is None else max(0, loud[0] - keep)
        end = min(len(audio), loud[-1] + 1 + keep)
        if tail is not None:
            yield np.zeros(max(0, int(gap * rate) - 2 * keep), dtype=np.float32)
        yield audio[start:end]
        tail = audio[end:]
    if tail is not None and len(tail):
        yield tail


def _cached_hf_file(repo_id: str, filename: str) -> Optional[str]:
    """Path of a file already in the Hugging Face cache, else None. Loading through the hub instead
    asks the network whether the file changed, which costs time online and up to a timeout offline."""
    try:
        from huggingface_hub import try_to_load_from_cache
        path = try_to_load_from_cache(repo_id, filename)
    except Exception:
        return None
    return path if isinstance(path, str) and os.path.exists(path) else None


def write_wav(path: str, audio: np.ndarray, rate: int) -> None:
    try:
        import soundfile as sf
        sf.write(path, audio, rate)
        return
    except ImportError:
        pass
    import wave
    int_audio = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(int_audio.tobytes())


def render(chunks: Iterable[np.ndarray], rate: int, path: str, play: bool) -> Optional[np.ndarray]:
    """
    Writes the audio chunks, concatenated, to the wav file `path`; with `play`, also plays each chunk
    as soon as it is synthesized instead of after the whole text. Returns the audio, or None if there was none.
    """
    out = None
    collected = []
    try:
        for chunk in chunks:
            if out is None and play:
                try:
                    out = playback.OutputStream(rate)
                except Exception as e:
                    log.debug(f"No streaming audio output ({e}); playing the file afterwards")
                    play = False
            if out is not None:
                out.write(chunk)
            collected.append(chunk)
        if not collected:
            return None
        audio = np.concatenate(collected, axis=0) if len(collected) > 1 else collected[0]
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        write_wav(path, audio, rate)
    finally:
        if out is not None:
            out.close()  # returns once everything has been played
    if play and out is None:
        play_audio(path)
    return audio


class TTS:
    """
    Kokoro-82M Text-to-Speech engine integration for Stewart.
    Lightweight, fast CPU neural speech synthesis.
    """

    def __init__(self, config: dict, lang: str):
        self.lang = lang
        self.config = config
        tts_cfg = config.get("audio", {}).get("tts", {})
        self.enabled = tts_cfg.get("enable", True)
        self.engine = tts_cfg.get("engine", "kokoro").lower()

        # Kokoro does not support Russian; automatically use Silero for Russian
        if self.lang == "ru" and self.engine in ("kokoro", "auto"):
            self.engine = "silero"

        lang_cfg = tts_cfg.get(lang, {})
        sex = lang_cfg.get("sex", "m")
        if self.engine == "silero":
            from audio.tts.silero import SileroTTS
            self.silero = SileroTTS(config, lang)
            self.default_voice = self.silero.default_voice
            self.lang_code = "ru"
            self.speed = float(tts_cfg.get("speed", 1.0))
            self._pipeline = None
            self._init_thread = None
            if self.enabled:
                playback.prepare()
        else:
            self.silero = None
            self.default_voice = (
                lang_cfg.get("voice")
                or lang_cfg.get(sex)
                or ("af_heart" if sex == "f" else "am_adam")
            )
            self.lang_code = lang_cfg.get("lang_code") or LANGUAGE_CODES.get(lang.lower(), "a")
            self.speed = float(tts_cfg.get("speed", 1.0))

            self._pipeline_lock = threading.Lock()
            self._pipeline: Optional[object] = None
            self._init_thread = None

            if self.enabled:
                playback.prepare()
                # Pre-warm Kokoro pipeline in background thread so application startup is instantaneous
                self._init_thread = threading.Thread(target=self._init_pipeline, daemon=True, name="Kokoro-Init")
                self._init_thread.start()

    @property
    def active(self) -> bool:
        return self.enabled

    @property
    def pipeline(self):
        return self.get_pipeline()

    def get_pipeline(self):
        if self.engine == "silero":
            return self.silero.get_model() if self.silero else None
        if self._pipeline is None:
            if self._init_thread and self._init_thread.is_alive():
                self._init_thread.join()
            elif self._pipeline is None and self.enabled:
                self._init_pipeline()
        return self._pipeline

    def _init_pipeline(self) -> None:
        TORCH_READY.wait(timeout=60)
        with self._pipeline_lock:
            if self._pipeline is not None:
                return
            try:
                from kokoro import KPipeline
            except (ImportError, Exception):
                log.warning("Kokoro is not installed. To enable TTS, run: pip install kokoro soundfile")
                return

            torch_threads.use(torch_threads.default_count())
            try:
                log.info(f"Initializing Kokoro TTS pipeline with lang_code='{self.lang_code}'...")
                pipeline = KPipeline(lang_code=self.lang_code, repo_id=KOKORO_REPO, model=self._local_kokoro_model())
                log.info("Kokoro TTS pipeline successfully initialized")
            except Exception as e:
                log.warning(f"Could not initialize Kokoro TTS pipeline: {e}")
                return

            # The first synthesis loads the voice and initializes the model's kernels (about a second):
            # do it now, so the first real answer does not wait for it.
            try:
                for _ in pipeline("Hello.", voice=self._local_voice(pipeline, self.default_voice), speed=self.speed):
                    pass
            except Exception as e:
                log.debug(f"Kokoro warm-up failed: {e}")
            self._pipeline = pipeline

    @staticmethod
    def _local_kokoro_model():
        """The Kokoro model built from the Hugging Face cache, or True (Kokoro downloads it) when not cached."""
        from kokoro import KModel
        config = _cached_hf_file(KOKORO_REPO, "config.json")
        weights = _cached_hf_file(KOKORO_REPO, KModel.MODEL_NAMES[KOKORO_REPO])
        if not (config and weights):
            return True
        try:
            import torch
            if torch.cuda.is_available():
                device = "cuda"
            elif os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK") == "1" and torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cpu"
            return KModel(repo_id=KOKORO_REPO, config=config, model=weights).to(device).eval()
        except Exception as e:
            log.debug(f"Loading the cached Kokoro model failed ({e}); letting Kokoro fetch it")
            return True

    @staticmethod
    def _local_voice(pipeline, voice: str) -> str:
        """`voice` ("am_adam" or a blend "af_heart,af_bella") with cached voices given as file paths."""
        parts = []
        for name in voice.split(","):
            path = None if name.endswith(".pt") else _cached_hf_file(pipeline.repo_id, f"voices/{name}.pt")
            parts.append(path or name)
        return ",".join(parts)

    def synthesize(self, text: str, path: str, voice: Optional[str] = None, speed: float = 1.0,
                   play: bool = False) -> str:
        """Synthesizes text to a wav file using the configured engine; with `play`, plays it while synthesizing."""
        if self.engine == "silero" and self.silero:
            return self.silero.synthesize(text, path, voice=voice, speed=speed, play=play)

        pipeline = self.get_pipeline()
        if not pipeline:
            raise RuntimeError("Kokoro pipeline is not initialized.")

        voice = self._local_voice(pipeline, voice or self.default_voice)
        torch_threads.use(torch_threads.default_count())

        def chunks(part):
            for _, _, audio in pipeline(part, voice=voice, speed=speed):
                if hasattr(audio, "numpy"):
                    audio = audio.numpy()
                elif hasattr(audio, "cpu"):
                    audio = audio.cpu().numpy()
                if isinstance(audio, np.ndarray):
                    yield audio

        # Kokoro synthesizes a text of several sentences in one piece; when it is played, it is synthesized
        # sentence by sentence instead, so playback starts after the first sentence.
        sentences = split_sentences(text) if play else []
        if len(sentences) > 1:
            def sentence_audio():
                for sentence in sentences:
                    parts = list(chunks(sentence))
                    if parts:
                        yield np.concatenate(parts) if len(parts) > 1 else parts[0]
            audio_chunks = join_sentences(sentence_audio(), 24000, KOKORO_SENTENCE_GAP)
        else:
            audio_chunks = chunks(text)
        full_audio = render(audio_chunks, 24000, path, play)
        if full_audio is None:
            raise RuntimeError(f"Kokoro produced no audio output for: '{text}'")
        log.debug(f"Kokoro synthesized {len(full_audio) / 24000:.2f}s of audio to {path}")
        return path

    def say(
        self,
        text: str,
        no_audio: bool = False,
        prosody: int = 100,
        speaker: Optional[str] = None,
        path: Optional[str] = None,
    ) -> None:
        """Synthesize and optionally play back text."""
        pipeline = self.get_pipeline()
        if not self.enabled or not pipeline:
            log.debug(f"TTS inactive, skipping speech: {text}")
            return

        if path is None:
            os.makedirs(TTS_CACHE_DIR, exist_ok=True)
            path = str(TTS_CACHE_DIR / "audio.wav")

        text = self.parse_config_answers(text)
        voice = speaker or self.default_voice
        speed = (prosody / 100.0) if prosody else self.speed

        try:
            self.synthesize(text, path, voice=voice, speed=speed, play=not no_audio)
        except Exception as e:
            log.error(f"Error during {self.engine} speech synthesis: {e}")

        log.debug(text)

    def parse_config_answers(self, string: str, module=None) -> str:
        """Parse dynamic answer templates with brackets, e.g. [get_part_of_day]."""
        if not string or not isinstance(string, str):
            return string or ""

        # Normalize accidental YAML backslash escaping e.g. \[get_weather_description]
        string = string.replace("\\[", "[")

        if not module:
            try:
                module = import_module(f"utils.lang.{self.lang}")
            except ImportError:
                return string

        pattern = re.compile(r"\[(.*?)]")
        matches = pattern.findall(string)

        for match in matches:
            if hasattr(module, match):
                func = getattr(module, match)
                if callable(func):
                    res = str(func()).strip()
                    string = string.replace(f"[{match}]", res)

        # Normalize double periods e.g. "..., сэр.. Чем..." -> "..., сэр. Чем..."
        string = re.sub(r"\.{2,}", ".", string)
        string = re.sub(r"\s+", " ", string).strip()

        return string


