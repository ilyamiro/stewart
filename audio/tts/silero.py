"""Russian speech synthesis: Silero v5_6_ru through voicesynth, on ONNX Runtime.
"""
import logging
import threading
from typing import Optional

from audio.tts.russian import clean_for_russian_tts
from audio.tts.synthesis import join_sentences, render, split_sentences

log = logging.getLogger("tts.silero")

# Downloaded by voicesynth on first use into ~/.cache/voicesynth/onnx/.
SILERO_MODEL = "v5_6_ru"
# The ONNX backend synthesizes at 48 kHz only.
SAMPLE_RATE = 48000
AVAILABLE_SPEAKERS = ["aidar", "baya", "kseniya", "xenia", "eugene"]
DEFAULT_SPEAKERS = {
    "m": "aidar",
    "f": "baya",
}
CYRILLIC = set("абвгдежзийклмнопрстуфхцчшщъыьэюяё")
# Silence Silero leaves between the sentences of one text.
SENTENCE_GAP = 0.45


class SileroTTS:
    """
    Silero Russian Text-to-Speech engine integration for Stewart.
    Neural speech synthesis on CPU through voicesynth's ONNX Runtime backend (no PyTorch).
    """

    def __init__(self, config: dict, lang: str = "ru"):
        self.lang = lang
        self.config = config
        tts_config = config.get("audio", {}).get("tts", {})
        self.enabled = tts_config.get("enable", True)

        ru_config = tts_config.get("ru", {})
        lang_config = tts_config.get(lang, {}) if lang == "ru" else ru_config
        sex = lang_config.get("sex", ru_config.get("sex", "m"))
        voice = (
            lang_config.get("voice")
            or ru_config.get("voice")
            or lang_config.get(sex)
            or ru_config.get(sex)
        )
        if voice in AVAILABLE_SPEAKERS:
            self.default_voice = voice
        else:
            self.default_voice = DEFAULT_SPEAKERS.get(sex, "eugene")

        self.sample_rate = SAMPLE_RATE
        self.speed = float(tts_config.get("speed", 1.0))

        self._model = None
        self._model_lock = threading.Lock()
        self._init_thread = None

        if self.enabled:
            self._init_thread = threading.Thread(
                target=self._init_pipeline, daemon=True, name="Silero-Init"
            )
            self._init_thread.start()

    @property
    def active(self) -> bool:
        return self.enabled

    @property
    def model(self):
        return self.get_model()

    def get_model(self):
        if self._model is None:
            if self._init_thread and self._init_thread.is_alive():
                self._init_thread.join()
            elif self._model is None and self.enabled:
                self._init_pipeline()
        return self._model

    def _init_pipeline(self) -> None:
        with self._model_lock:
            if self._model is not None:
                return
            try:
                import voicesynth
                from voicesynth import Model, Synthesizer
            except ImportError:
                log.error("voicesynth is not installed. To enable Russian TTS, run: pip install 'voicesynth[onnx]'")
                return

            voicesynth.disable_logging()  # it logs every synthesis to stderr through its own handler
            try:
                log.info(f"Loading Silero TTS model {SILERO_MODEL} (ONNX)...")
                model = Synthesizer(Model(SILERO_MODEL, backend="onnx", show_download=False), sample_rate=SAMPLE_RATE)
                log.info("Silero TTS model loaded successfully")
            except Exception as e:
                log.error(f"Could not initialize Silero TTS pipeline: {e}")
                return
            # The first synthesis is slower than later ones: pay it now, not on the first answer.
            try:
                model.generate("привет", speaker=self.default_voice)
            except Exception as e:
                log.debug(f"Silero warm-up failed: {e}")
            self._model = model

    def synthesize(
        self,
        text: str,
        path: str,
        voice: Optional[str] = None,
        speed: float = 1.0,
        play: bool = False,
    ) -> str:
        """
        Synthesizes text to a WAV audio file using Silero TTS; with `play`, also plays it.
        A text of several sentences is synthesized sentence by sentence while the previous ones play,
        so the answer starts after its first sentence rather than after all of it.
        """
        loaded = self.get_model()
        if not loaded:
            raise RuntimeError("Silero TTS model is not initialized.")

        model = loaded
        speaker = voice or self.default_voice
        if speaker not in AVAILABLE_SPEAKERS:
            speaker = self.default_voice
            if speaker not in AVAILABLE_SPEAKERS:
                speaker = "eugene"

        clean_text = clean_for_russian_tts(text or "")
        if not clean_text or not any(c in CYRILLIC for c in clean_text):
            log.debug(f"Silero: text '{text}' has no synthesizable Russian Cyrillic characters after cleaning, skipping.")
            return path

        sentences = [s for s in split_sentences(clean_text) if any(c in CYRILLIC for c in s)] if play else []

        def synthesize(part):
            try:
                return model.generate(part, prosody_rate=round(self.speed * 100), speaker=speaker)
            except Exception as e:
                raise RuntimeError(f"Silero TTS synthesis error: {e}") from e

        if len(sentences) > 1:
            chunks = join_sentences((synthesize(s) for s in sentences), self.sample_rate, SENTENCE_GAP)
        else:
            chunks = iter([synthesize(clean_text)])
        audio_np = render(chunks, self.sample_rate, path, play)
        if audio_np is not None:
            log.debug(f"Silero synthesized {len(audio_np) / self.sample_rate:.2f}s audio to {path}")
        return path
