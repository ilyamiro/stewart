"""Text to speech: Linnet (audio/tts/linnet.py) or Supertonic for English, Silero (audio/tts/silero.py) for Russian, and the
joining and writing of the audio."""
from __future__ import annotations

import logging
import os
import re
import threading
from typing import TYPE_CHECKING, Iterable, Optional

from audio.tts import playback
from audio.tts.playback import play_audio
from utils.constants import TTS_CACHE_DIR
from utils.system import free_memory

if TYPE_CHECKING:
    import numpy as np

log = logging.getLogger("tts")

# Supertonic's original English-only 66M model.
SUPERTONIC_MODEL = "supertonic"
# Its default, one per core, makes it two to three times slower
SUPERTONIC_THREADS = 4
SUPERTONIC_VOICES = {"m": "M1", "f": "F1"}
# Silence Supertonic leaves between the chunks of one text.
SUPERTONIC_SENTENCE_GAP = 0.3
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str) -> list:
    """The sentences of `text`, split after . ! ? or …"""
    return [sentence for sentence in SENTENCE_END.split(text.strip()) if sentence.strip()]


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
    """Writes mono `audio` to a wav file, with soundfile if it is installed."""
    try:
        import soundfile
        soundfile.write(path, audio, rate)
        return
    except ImportError:
        pass
    import wave
    import numpy as np

    int_audio = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(rate)
        wav_file.writeframes(int_audio.tobytes())


def render(chunks: Iterable[np.ndarray], rate: int, path: str, play: bool) -> Optional[np.ndarray]:
    """
    Writes the audio chunks, concatenated, to the wav file `path`; with `play`, also plays each chunk
    as soon as it is synthesized instead of after the whole text. Returns the audio, or None if there was none.
    """
    stream = None
    collected = []
    try:
        for chunk in chunks:
            if stream is None and play:
                try:
                    stream = playback.OutputStream(rate)
                except Exception as e:
                    log.debug(f"No streaming audio output ({e}); playing the file afterwards")
                    play = False
            if stream is not None:
                stream.write(chunk)
            collected.append(chunk)
        if not collected:
            return None
        import numpy as np

        audio = np.concatenate(collected, axis=0) if len(collected) > 1 else collected[0]
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        write_wav(path, audio, rate)
    finally:
        if stream is not None:
            stream.close()  # returns once everything has been played
    if play and stream is None:
        play_audio(path)
    return audio


class TTS:
    """
    Text-to-speech for Stewart: Linnet or Supertonic (ONNX) for English, Silero through voicesynth (ONNX) for Russian.
    """

    def __init__(self, config: dict, lang: str, load: bool = True):
        """
        With `load`, the model is loaded in the background; else, or if not `audio.tts.enable`, once it is needed, which
        without `enable` is never.
        """
        self.lang = lang
        self.config = config
        tts_config = config.get("audio", {}).get("tts", {})
        self.enabled = tts_config.get("enable", True)
        self.engine = tts_config.get("engine", "linnet").lower()

        # The other engines only speak English
        if self.lang == "ru":
            self.engine = "silero"

        lang_config = tts_config.get(lang, {})
        sex = lang_config.get("sex", "m")
        self.speed = float(tts_config.get("speed", 1.0))
        if self.engine == "silero":
            from audio.tts.silero import SileroTTS
            self._other = SileroTTS(config, lang, load=False)
            self.default_voice = self._other.default_voice
        elif self.engine == "linnet":
            from audio.tts.linnet import LinnetTTS
            self._other = LinnetTTS(config)
            self.default_voice = self._other.default_voice
        else:
            self._other = None  # the engine of a class of its own, else it is Supertonic
            self.default_voice = lang_config.get("voice") or lang_config.get(sex) or SUPERTONIC_VOICES.get(sex, "M1")

            self._model_lock = threading.Lock()
            self._model: Optional[object] = None
            self._styles = {}
        if load:
            self.load()

    def load(self):
        """Loads the model in the background, so that the first answer does not wait for it."""
        if not self.enabled:
            return
        playback.prepare()
        if self._other:
            self._other.load()
        elif self._model is None:
            threading.Thread(target=self._init_model, daemon=True, name="Supertonic-Init").start()

    def unload(self):
        """Lets go of the model until it is needed again, after what is being said."""
        if self._other:
            self._other.unload()
        else:
            with self._model_lock:
                self._model, self._styles = None, {}
        free_memory()

    @property
    def loaded(self) -> bool:
        return (self._other or self)._model is not None

    @property
    def active(self) -> bool:
        return self.enabled

    def get_model(self):
        """The engine's model, waiting for it to load; None if it cannot be loaded."""
        if self._other:
            return self._other.get_model()
        model = self._model
        if model is None and self.enabled:
            model = self._init_model()
        return model

    def _init_model(self):
        """Supertonic's model, loaded if it is not yet; None if it cannot be."""
        with self._model_lock:
            if self._model is not None:
                return self._model
            try:
                from supertonic import TTS as Supertonic
            except ImportError:
                log.warning("Supertonic is not installed. To enable TTS, run: pip install supertonic")
                return

            try:
                log.info(f"Loading Supertonic TTS model '{SUPERTONIC_MODEL}'...")
                model = Supertonic(model=SUPERTONIC_MODEL, auto_download=True, intra_op_num_threads=SUPERTONIC_THREADS)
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
            return model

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
        if self._other:
            return self._other.synthesize(text, path, voice=voice, speed=speed, play=play)

        model = self.get_model()
        if not model:
            raise RuntimeError("Supertonic TTS model is not loaded.")

        style = self._style(model, voice or self.default_voice)
        # Supertonic refuses a text with any character it cannot pronounce: drop those characters.
        _, unsupported = model.model.text_processor.validate_text(text)
        if unsupported:
            text = re.sub(r"\s+", " ", "".join(char for char in text if char not in unsupported)).strip()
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
                (audio for audio in map(synthesize, sentences) if audio is not None), rate, SUPERTONIC_SENTENCE_GAP)
        else:
            audio_chunks = (audio for audio in [synthesize(text)] if audio is not None)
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

        voice = speaker or self.default_voice
        speed = (prosody or 100) / 100.0 * self.speed

        try:
            self.synthesize(text, path, voice=voice, speed=speed, play=not no_audio)
        except Exception as e:
            log.error(f"Error during {self.engine} speech synthesis: {e}")

        log.debug(text)
