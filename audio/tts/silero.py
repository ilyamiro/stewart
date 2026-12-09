import logging
import os
import threading
from pathlib import Path
from typing import Optional

from audio.tts.russian import clean_for_russian_tts
from audio.tts.synthesis import TORCH_READY, join_sentences, render, split_sentences
from utils import torch_threads
from utils.constants import PROJECT_DIR, USER_CACHE_DIR

log = logging.getLogger("tts.silero")

SILERO_V5_RU_URL = "https://models.silero.ai/models/tts/ru/v5_ru.pt"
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
    High-performance neural speech synthesis on CPU using PyTorch / Torch Package (with ONNX support if present).
    """

    def __init__(self, config: dict, lang: str = "ru"):
        self.lang = lang
        self.config = config
        tts_cfg = config.get("audio", {}).get("tts", {})
        self.enabled = tts_cfg.get("enable", True)

        ru_cfg = tts_cfg.get("ru", {})
        lang_cfg = tts_cfg.get(lang, {}) if lang == "ru" else ru_cfg
        sex = lang_cfg.get("sex", ru_cfg.get("sex", "m"))
        voice = (
            lang_cfg.get("voice")
            or ru_cfg.get("voice")
            or lang_cfg.get(sex)
            or ru_cfg.get(sex)
        )
        if voice in AVAILABLE_SPEAKERS:
            self.default_voice = voice
        else:
            self.default_voice = DEFAULT_SPEAKERS.get(sex, "eugene")

        self.sample_rate = int(ru_cfg.get("sample_rate", lang_cfg.get("sample_rate", 24000)))
        self.speed = float(tts_cfg.get("speed", 1.0))

        self.onnx_model_path = ru_cfg.get("onnx_model_path", lang_cfg.get("onnx_model_path"))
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

    def _resolve_model_path(self) -> Path:
        """Locates or downloads the Silero v5 Russian model."""
        candidates = [
            Path(PROJECT_DIR) / "audio/tts/models/v5_ru.pt",
            USER_CACHE_DIR / "models/v5_ru.pt",
            Path.home() / ".cache/stewart/models/v5_ru.pt",
        ]
        for candidate in candidates:
            if candidate.exists() and candidate.stat().st_size > 1024 * 1024:
                return candidate

        target = USER_CACHE_DIR / "models/v5_ru.pt"
        target.parent.mkdir(parents=True, exist_ok=True)
        log.info(f"Downloading Silero TTS v5 Russian model from {SILERO_V5_RU_URL}...")
        try:
            import torch
            torch.hub.download_url_to_file(SILERO_V5_RU_URL, str(target))
            log.info(f"Downloaded Silero v5 model to {target}")
            return target
        except Exception as e:
            log.error(f"Failed to download Silero model: {e}")
            raise

    def _init_pipeline(self) -> None:
        TORCH_READY.wait(timeout=60)
        torch_threads.use(torch_threads.default_count())

        with self._model_lock:
            if self._model is not None:
                return

            if self.onnx_model_path and os.path.exists(self.onnx_model_path):
                try:
                    import onnxruntime as ort
                    log.info(f"Initializing Silero TTS via ONNX Runtime: {self.onnx_model_path}")
                    session = ort.InferenceSession(self.onnx_model_path)
                    self._model = ("onnx", session)
                    log.info("Silero ONNX TTS model loaded successfully")
                    return
                except Exception as e:
                    log.warning(f"Could not load Silero ONNX model ({e}), falling back to PyTorch")

            try:
                import torch
                model_path = self._resolve_model_path()
                log.info(f"Loading Silero TTS model from {model_path}...")
                importer = torch.package.PackageImporter(str(model_path))
                model = importer.load_pickle("tts_models", "model")
                device = torch.device("cpu")
                model.to(device)
                log.info("Silero TTS v5 Russian model loaded successfully")
                # The first synthesis takes ~0.6 s longer than later ones: pay it now, not on the first answer.
                try:
                    model.apply_tts(text="привет", speaker=self.default_voice, sample_rate=self.sample_rate)
                except Exception as e:
                    log.debug(f"Silero warm-up failed: {e}")
                self._model = ("torch", model)
            except Exception as e:
                log.error(f"Could not initialize Silero TTS pipeline: {e}")
                self._model = None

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

        backend, model = loaded
        speaker = voice or self.default_voice
        if speaker not in AVAILABLE_SPEAKERS:
            speaker = self.default_voice
            if speaker not in AVAILABLE_SPEAKERS:
                speaker = "eugene"

        clean_text = clean_for_russian_tts(text or "")
        if not clean_text or not any(c in CYRILLIC for c in clean_text):
            log.debug(f"Silero: text '{text}' has no synthesizable Russian Cyrillic characters after cleaning, skipping.")
            return path

        if backend == "onnx":
            raise NotImplementedError("ONNX session inference without pre-processing not configured.")

        torch_threads.use(torch_threads.default_count())
        sentences = [s for s in split_sentences(clean_text) if any(c in CYRILLIC for c in s)] if play else []

        def synthesize(part):
            try:
                return model.apply_tts(text=part, speaker=speaker, sample_rate=self.sample_rate).cpu().numpy()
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
