"""English speech synthesis: Linnet 35M (https://github.com/VoxRT/LinnetTTS), which plays while it is still being made."""
import logging
import threading
from typing import Optional

from audio.tts.synthesis import render, split_sentences

log = logging.getLogger("tts.linnet")

REPO = "VoxRT/linnet-en-35m"  # downloaded on first use into ~/.cache/huggingface, 83 MB
REVISION = "2a8dab99038cd905868fce06997cccb4d491d1a0"
VOICES = {"m": "linnet-en-m1", "f": "linnet-en-f1"}
SENTENCE_GAP = 0.15  # seconds between sentences, besides the silence each has at its ends


class LinnetTTS:
    """Linnet, through its own runtime on the processor: the first sound comes after some 50 ms. It has no speed."""

    def __init__(self, config: dict):
        tts_config = config.get("audio", {}).get("tts", {})
        self.enabled = tts_config.get("enable", True)
        self.default_voice = VOICES.get(tts_config.get("en", {}).get("sex", "m"), VOICES["m"])
        self._model = None  # (linnet_tts.Model, its voice)
        self._model_lock = threading.Lock()

    def load(self):
        """Loads the model in the background, so that the first answer does not wait for it."""
        if self.enabled and self._model is None:
            threading.Thread(target=self._init_model, daemon=True, name="Linnet-Init").start()

    def unload(self):
        """Lets go of the model until it is needed again."""
        with self._model_lock:
            self._model = None

    def get_model(self):
        """The model and its voice, waiting for them to load; None if they cannot be loaded."""
        model = self._model
        if model is None and self.enabled:
            model = self._init_model()
        return model

    def _init_model(self):
        with self._model_lock:
            if self._model is not None:
                return self._model
            try:
                import linnet_tts
                from huggingface_hub import hf_hub_download

                log.info("Loading Linnet TTS model...")
                weights, tokenizer, voice = (hf_hub_download(REPO, file, revision=REVISION) for file in (
                    "linnet-en-35m.fp16.safetensors", "tokenizer.model", f"voices/{self.default_voice}.npy"))
                model = linnet_tts.Model(weights, tokenizer)
                self._model = model, model.load_voice(voice)
                log.info("Linnet TTS model loaded")
            except Exception as e:
                log.error(f"Could not load Linnet TTS model: {e}")
            return self._model

    def synthesize(self, text: str, path: str, voice: Optional[str] = None, speed: float = 1.0, play: bool = False) -> str:
        """Synthesizes `text` to the wav file `path`; with `play`, plays it meanwhile. `voice` and `speed` are not used."""
        loaded = self.get_model()
        if not loaded:
            raise RuntimeError("Linnet TTS model is not loaded.")
        model, voice = loaded
        rate = model.sample_rate

        def chunks():
            import numpy as np

            for number, sentence in enumerate(split_sentences(text)):  # it says at most 24 s at once
                if number:
                    yield np.zeros(int(SENTENCE_GAP * rate), dtype=np.float32)
                yield from model.session(voice).primed(sentence)

        audio = render(chunks(), rate, path, play)
        if audio is None:
            raise RuntimeError(f"Linnet produced no audio output for: '{text}'")
        log.debug(f"Linnet synthesized {len(audio) / rate:.2f}s of audio to {path}")
        return path
