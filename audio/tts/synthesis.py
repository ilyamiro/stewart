from __future__ import annotations

import logging
import os
import re
import threading
from importlib import import_module
from typing import TYPE_CHECKING, Iterable, Optional

from audio.tts import playback
from audio.tts.playback import play_audio  # also imported from here by main.py and api/speech.py
from utils.constants import TTS_CACHE_DIR

if TYPE_CHECKING:
    import numpy as np

log = logging.getLogger("tts")

# Supertonic's original English-only 66M model.
SUPERTONIC_MODEL = "supertonic"
SUPERTONIC_VOICES = {"m": "M1", "f": "F1"}
# Silence Supertonic leaves between the chunks of one text.
SUPERTONIC_SENTENCE_GAP = 0.3
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str) -> list:
    return [s for s in SENTENCE_END.split(text.strip()) if s.strip()]


def join_sentences(sentence_audio: Iterable[np.ndarray], rate: int, gap: float,
                   threshold: float = 0.01, margin: float = 0.03):
    """
    Joins sentences synthesized one at a time so that they sound like one text: an engine pads a sentence
    synthesized on its own with more or less silence than it leaves between the sentences
    of a text, so the silence at each joint becomes `gap` seconds. Yields each sentence as soon as it is
    ready; the lead-in of the first and the tail of the last are kept as synthesized.
    """
    import numpy as np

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


def write_wav(path: str, audio: np.ndarray, rate: int) -> None:
    try:
        import soundfile as sf
        sf.write(path, audio, rate)
        return
    except ImportError:
        pass
    import wave
    import numpy as np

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
        import numpy as np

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
    Text-to-speech for Stewart: Supertonic (ONNX) for English, Silero through voicesynth (ONNX) for Russian.
    """

    def __init__(self, config: dict, lang: str):
        self.lang = lang
        self.config = config
        tts_cfg = config.get("audio", {}).get("tts", {})
        self.enabled = tts_cfg.get("enable", True)
        self.engine = tts_cfg.get("engine", "supertonic").lower()

        # Supertonic's model is English-only; automatically use Silero for Russian
        if self.lang == "ru" and self.engine in ("supertonic", "auto"):
            self.engine = "silero"

        lang_cfg = tts_cfg.get(lang, {})
        sex = lang_cfg.get("sex", "m")
        self.speed = float(tts_cfg.get("speed", 1.0))
        self._init_thread = None
        if self.engine == "silero":
            from audio.tts.silero import SileroTTS
            self.silero = SileroTTS(config, lang)
            self.default_voice = self.silero.default_voice
            self._model = None
            if self.enabled:
                playback.prepare()
        else:
            self.silero = None
            self.default_voice = lang_cfg.get("voice") or lang_cfg.get(sex) or SUPERTONIC_VOICES.get(sex, "M1")

            self._model_lock = threading.Lock()
            self._model: Optional[object] = None
            self._styles = {}

            if self.enabled:
                playback.prepare()
                # Load Supertonic in a background thread so application startup is instantaneous
                self._init_thread = threading.Thread(target=self._init_model, daemon=True, name="Supertonic-Init")
                self._init_thread.start()

    @property
    def active(self) -> bool:
        return self.enabled

    def get_model(self):
        if self.engine == "silero":
            return self.silero.get_model() if self.silero else None
        if self._model is None:
            if self._init_thread and self._init_thread.is_alive():
                self._init_thread.join()
            elif self._model is None and self.enabled:
                self._init_model()
        return self._model

    def _init_model(self) -> None:
        with self._model_lock:
            if self._model is not None:
                return
            try:
                from supertonic import TTS as Supertonic
            except ImportError:
                log.warning("Supertonic is not installed. To enable TTS, run: pip install supertonic")
                return

            try:
                log.info(f"Loading Supertonic TTS model '{SUPERTONIC_MODEL}'...")
                model = Supertonic(model=SUPERTONIC_MODEL, auto_download=True)
                log.info("Supertonic TTS model loaded")
            except Exception as e:
                log.warning(f"Could not load Supertonic TTS model: {e}")
                return

            # The first synthesis initializes the model's kernels: do it now, so the first real answer
            # does not wait for it.
            try:
                model.synthesize("Hello.", voice_style=self._style(model, self.default_voice), speed=self.speed)
            except Exception as e:
                log.debug(f"Supertonic warm-up failed: {e}")
            self._model = model

    def _style(self, model, voice: str):
        """The voice style named `voice` (M1-M5, F1-F5), or the default voice's for an unknown name."""
        if voice not in model.voice_style_names:
            log.debug(f"Unknown Supertonic voice '{voice}', using '{self.default_voice}'")
            voice = self.default_voice if self.default_voice in model.voice_style_names else "M1"
        if voice not in self._styles:
            self._styles[voice] = model.get_voice_style(voice)
        return self._styles[voice]

    def synthesize(self, text: str, path: str, voice: Optional[str] = None, speed: float = 1.0,
                   play: bool = False) -> str:
        """Synthesizes text to a wav file using the configured engine; with `play`, plays it while synthesizing."""
        if self.engine == "silero" and self.silero:
            return self.silero.synthesize(text, path, voice=voice, speed=speed, play=play)

        model = self.get_model()
        if not model:
            raise RuntimeError("Supertonic TTS model is not loaded.")

        style = self._style(model, voice or self.default_voice)
        # Supertonic refuses a text with any character it cannot pronounce: drop those characters.
        _, unsupported = model.model.text_processor.validate_text(text)
        if unsupported:
            text = re.sub(r"\s+", " ", "".join(c for c in text if c not in unsupported)).strip()
        rate = model.sample_rate

        def synthesize(part):
            if not part.strip():
                return None
            wav, _ = model.synthesize(part, voice_style=style, speed=speed)
            return wav[0]

        # When the text is played, it is synthesized sentence by sentence, so playback starts after the
        # first sentence rather than after all of it.
        sentences = split_sentences(text) if play else []
        if len(sentences) > 1:
            audio_chunks = join_sentences(
                (a for a in map(synthesize, sentences) if a is not None), rate, SUPERTONIC_SENTENCE_GAP)
        else:
            audio_chunks = (a for a in [synthesize(text)] if a is not None)
        full_audio = render(audio_chunks, rate, path, play)
        if full_audio is None:
            raise RuntimeError(f"Supertonic produced no audio output for: '{text}'")
        log.debug(f"Supertonic synthesized {len(full_audio) / rate:.2f}s of audio to {path}")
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
        model = self.get_model()
        if not self.enabled or not model:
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


