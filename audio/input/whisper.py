"""
Speech recognition with Whisper through faster-whisper (CTranslate2).

Like GigaAM, Whisper takes whole utterances: gigaam.Utterances cuts them out and has them transcribed on a thread of its
own, so that the microphone is read meanwhile. On a processor a transcript takes seconds, so the utterance in progress is
transcribed again for the partial transcript only on a graphics card.
"""
import logging
import re

import numpy as np

from audio.input.corrector import WhisperVoiceCorrector
from audio.input.voice_isolator import isolate_voice

log = logging.getLogger("stt")

SAMPLE_RATE = 16000
PRESETS = {  # audio.stt.strength
    "low": {"model": "tiny", "beam_size": 1},
    "fast": {"model": "tiny", "beam_size": 1},
    "medium": {"model": "base", "beam_size": 2},
    "balanced": {"model": "base", "beam_size": 2},
    "high": {"model": "small", "beam_size": 5},
    "precise": {"model": "small", "beam_size": 5},
    "very_high": {"model": "medium", "beam_size": 5},
    "ultra": {"model": "large-v3", "beam_size": 5},
    "maximum": {"model": "large-v3", "beam_size": 5},
}


class Whisper:
    """Transcribes 16 kHz 16-bit mono PCM: whisper(pcm) -> text. Loading raises what keeps the model from loading."""

    def __init__(self, lang: str, config: dict, vad, downloading=lambda model: None):
        """
        `vad` is a SileroVAD of its own (it keeps a state, and this runs on another thread than the listening);
        downloading(model) is called before a model that is not there yet is downloaded.
        """
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model

        stt = config.get("audio", {}).get("stt", {})
        preset = PRESETS.get(str(stt.get("strength", "high")).lower(), PRESETS["high"])
        model = stt.get("whisper_model") or stt.get("model") or preset["model"]
        if lang == "en" and model in ("tiny", "base", "small", "medium"):
            model = f"{model}.en"  # faster and better for English
        self.lang = lang
        self.beam_size = int(stt.get("beam_size", preset["beam_size"]))
        self._vad = vad

        device = stt.get("device", "auto")
        if device == "auto":
            import ctranslate2
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        compute_type = stt.get("compute_type", "default")
        if compute_type in ("default", "auto", None):
            compute_type = "int8" if device == "cpu" else "float16"
        self.fast = device == "cuda"

        try:
            # Without asking the network whether the model changed.
            path = download_model(model, local_files_only=True)
        except Exception:
            log.info(f"Downloading the Whisper model '{model}'")
            downloading(model)
            path = download_model(model)
        log.info(f"Loading the Whisper model '{model}' on the {device} ({compute_type})")
        self._model = WhisperModel(path, device=device, compute_type=compute_type)

        self.corrector = WhisperVoiceCorrector(lang=lang)
        self.hotwords = None
        self.prompt = None
        self(bytes(SAMPLE_RATE * 2))  # the first run is slower
        log.info(f"Whisper is ready (model: {model}, beam size: {self.beam_size})")

    def set_vocabulary(self, manager, triggers):
        """Biases the transcripts towards the wake words and the words of the commands."""
        vocabulary = manager.get_all_vocabulary()
        words, phrases = vocabulary["words"], vocabulary["phrases"]
        self.corrector.set_vocabulary(words, triggers=triggers, phrases=phrases)
        self.hotwords = " ".join(sorted(word for word in {*triggers, *words} if len(word) >= 2))
        self.prompt = f"{', '.join(triggers)}. {', '.join(phrases[:12])}." if phrases else ", ".join(triggers)
        log.info(f"Whisper vocabulary: {len(words)} words, {len(triggers)} wake words")

    def __call__(self, pcm: bytes) -> str:
        audio = isolate_voice(np.frombuffer(pcm, np.int16).astype(np.float32) / 32768, vad_model=self._vad,
                              sr=SAMPLE_RATE)
        # The default temperatures: decoding is tried again, less greedily, when the transcript repeats itself.
        segments, _ = self._model.transcribe(
            audio, language=self.lang, initial_prompt=self.prompt, hotwords=self.hotwords, beam_size=self.beam_size,
            vad_filter=False, condition_on_previous_text=False, word_timestamps=True)
        texts, words = [], []
        for segment in segments:
            texts.append(segment.text)
            for word in segment.words or []:
                clean = re.sub(r"[^\w]", "", word.word).lower()
                if clean:
                    words.append((clean, word.probability))
        text = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", " ".join(texts)).lower()).strip()
        if not text:
            return ""
        corrected = self.corrector.correct(text, words)
        if corrected != text:
            log.info(f"Whisper transcript corrected: '{text}' -> '{corrected}'")
        return corrected
