import collections
import os
import json
import threading
import ast
import logging
import shutil
import re
import functools
import importlib.util
from typing import Optional
from pathlib import Path

import numpy as np

from utils.system import silence_c_stderr

try:
    with silence_c_stderr():
        import pyaudio
except (ImportError, Exception):
    pyaudio = None

try:
    from audio.input.vosk_lib import KaldiRecognizer, Model, SpkModel, SetLogLevel
    if SetLogLevel:
        SetLogLevel(-1)
except (ImportError, Exception):
    try:
        from vosk import KaldiRecognizer, Model, SpkModel, SetLogLevel
        if SetLogLevel:
            SetLogLevel(-1)
    except (ImportError, Exception):
        KaldiRecognizer = Model = SpkModel = SetLogLevel = None

WhisperModel = None
openai_whisper = None

from utils.constants import PROJECT_DIR, USER_CACHE_DIR, USER_DATA_DIR
from audio.input import gigaam
from audio.input.corrector import WhisperVoiceCorrector
from audio.input.voice_isolator import isolate_voice
from audio.tts import playback

# Logging setup
log = logging.getLogger("stt")

# Configuration and model paths
SPK_MODEL_PATH = f"{PROJECT_DIR}/audio/input/models/vosk-model-speaker-recognition"
MODEL_BASE_PATH = f"{PROJECT_DIR}/audio/input/models"

WHISPER_STRENGTH_PRESETS = {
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

@functools.lru_cache(maxsize=16)
def _load_speaker_signature(lang: str):
    candidate_paths = [
        USER_DATA_DIR / f"vectors/{lang}.txt",
        Path(PROJECT_DIR) / f"audio/input/vectors/{lang}.txt"
    ]
    for path in candidate_paths:
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return ast.literal_eval(f.read().replace("\n", ""))
            except Exception as e:
                log.warning(f"Error loading speaker vector from {path}: {e}")
    return None


# Utility functions
def cosine_dist(x, y):
    """
    Calculate cosine similarity distance.

    Returns value between 0 and 1 for speaker matching.
    """
    return 1 - np.dot(np.array(x), np.array(y)) / (np.linalg.norm(x) * np.linalg.norm(y))


class STT:
    def __init__(self, lang: str, config: dict, size: str = None, backend: str = None):
        self.config = config
        stt_cfg = self.config.get("audio", {}).get("stt", {})
        raw_backend = backend or stt_cfg.get("backend") or stt_cfg.get("provider") or stt_cfg.get("engine") or "vosk"
        transcribe = self._load_gigaam() if raw_backend == "gigaam" and lang == "ru" else None
        if transcribe is not None:
            self.backend = "gigaam"
        elif raw_backend.lower() in ("whisper", "faster-whisper", "whisper.cpp", "whisper-cpp"):
            self.backend = "whisper"
        else:
            self.backend = "vosk"

        missing = []
        if pyaudio is None:
            missing.append("pyaudio")

        if self.backend == "vosk":
            if Model is None:
                missing.append("vosk")
        elif self.backend == "whisper":
            whisper_avail = any(importlib.util.find_spec(m) for m in ("faster_whisper", "whisper"))
            if not whisper_avail and shutil.which("whisper-cli") is None:
                missing.append("faster-whisper (or openai-whisper / whisper-cpp)")

        if missing:
            raise RuntimeError(f"Missing STT dependencies for backend '{self.backend}': {', '.join(missing)}")

        self.lang = lang
        strength = str(stt_cfg.get("strength", "high")).lower()
        preset = WHISPER_STRENGTH_PRESETS.get(strength, WHISPER_STRENGTH_PRESETS["high"])

        if self.backend in ("vosk", "gigaam"):
            vosk_model = size or stt_cfg.get("vosk_model") or stt_cfg.get("model")
            if not vosk_model or vosk_model in ("tiny", "base", "medium", "large"):
                vosk_model = "small"
            self.size = vosk_model
            self.beam_size = 1
        else:
            whisper_model = size or stt_cfg.get("whisper_model") or stt_cfg.get("model") or preset["model"]
            self.size = whisper_model
            self.beam_size = int(stt_cfg.get("beam_size", preset["beam_size"]))

        self.vad_threshold = float(stt_cfg.get("vad_threshold", 0.5))
        self.pause_threshold = float(stt_cfg.get("pause_threshold", 0.8))
        self.min_speech_duration = float(stt_cfg.get("min_speech_duration", 0.25))
        self._speaker_recognition = bool(stt_cfg.get("speaker-recognition", False))

        # Vosk VAD gate state: in silence only Silero VAD runs; Kaldi receives a 10-chunk (0.64 s)
        # pre-roll once speech is detected and closes after trailing silence.
        self._gate_open_threshold = min(self.vad_threshold, 0.25)
        self._gate_keep_threshold = min(self.vad_threshold * 0.5, 0.15)
        self._gate_final_quiet = 16
        self._gate_safety_quiet = 40
        self._gate_pre = collections.deque(maxlen=10)
        self._gate_open = False
        self._gate_quiet = 0
        self._gate_got_final = False
        self._last_partial_raw = ""
        self._last_partial_text = ""

        # -------- Audio Stream Initialization --------
        self.pyaudio_instance = playback.portaudio()  # shared with audio output
        if self.pyaudio_instance is None:
            raise RuntimeError("PortAudio could not be initialized")
        self.stream = self._initialize_audio_stream()

        # -------- VAD Model Loading --------
        self._vad_model = None
        self._vad_thread = None
        self._load_vad_model()

        # -------- Backend Specific Initialization --------
        if self.backend == "vosk":
            self.model_path = f"{MODEL_BASE_PATH}/vosk-model-{self.size}-{self.lang}"
            self._rec_lock = threading.Lock()
            self._mode_gen = 0
            self._restricted_model = False
            restricted = bool(stt_cfg.get("speech-mode-restricted", False))
            self.model = self._load_model(restricted=restricted)
            if stt_cfg.get("speaker-recognition"):
                self.spk_model = self._load_speaker_model()
            else:
                self.spk_model = None
            # In restricted mode App.run() builds the grammar recognizer directly once the command
            # set is loaded, avoiding a throwaway unrestricted recognizer (~40 ms + RAM).
            self.recognizer = None if restricted else self.create_new_recognizer()
            self.speech_buffer = b""
            self.pre_buffer = []
            self.silence_count = 0
            self.is_speaking = False
            self.corrector = None
            self.hotwords_str = None
            self.initial_prompt = None
            log.info(f"Initialized Vosk STT engine (model: {self.size}, lang: {self.lang})")
        elif self.backend == "gigaam":
            self.recognizer = self.model = self.spk_model = None
            self.utterances = gigaam.Utterances(transcribe, self.pause_threshold, self.min_speech_duration)
            log.info("Initialized GigaAM STT engine")
        else:
            self.recognizer = None
            self.spk_model = None
            self.model = None
            self._whisper_model = None
            self._whisper_lock = threading.Lock()
            self._whisper_thread = threading.Thread(target=self._init_whisper_background, daemon=True, name="Whisper-Init")
            self._whisper_thread.start()
            self.speech_buffer = b""
            self.pre_buffer = []
            self.silence_count = 0
            self.is_speaking = False
            self.corrector = WhisperVoiceCorrector(lang=self.lang)
            self.hotwords_str = None
            configured_triggers = self.config.get("settings", {}).get("trigger", {}).get("triggers", ["stewart"])
            if self.lang == "ru":
                self.initial_prompt = f"{', '.join(configured_triggers)}, Стюарт, закрой вкладку, открой страницу, поставь на паузу, включи музыку, сделай громче, выключи свет, поставь таймер, найди видео."
            else:
                self.initial_prompt = f"{', '.join(configured_triggers)}, Stewart, open tab, close tab, pause video, play music, volume up, volume down, next video, set timer, turn off lights, find video."
            log.info(f"Initialized Whisper STT engine (model: {self.size}, strength: {strength}, beam_size: {self.beam_size}, lang: {self.lang})")

    @staticmethod
    def _load_gigaam():
        """The GigaAM transcriber, or None (then Vosk takes over), e.g. without the internet to download it."""
        try:
            return gigaam.load()
        except Exception as e:
            log.error(f"GigaAM could not be loaded, using Vosk instead: {e}")
            return None

    def _initialize_audio_stream(self):
        """
        Set up PyAudio stream for audio input.

        Uses a mono, 16kHz, 16-bit format.
        """
        device_index = self.config.get("audio", {}).get("stt", {}).get("device_index")
        with playback.pa_lock, silence_c_stderr():
            open_kwargs = {
                "rate": 16000,
                "channels": 1,
                "format": pyaudio.paInt16,
                "input": True,
                "frames_per_buffer": 2048,
            }
            if device_index not in (None, ""):
                open_kwargs["input_device_index"] = int(device_index)
            stream = self.pyaudio_instance.open(**open_kwargs)
        log.debug("PyAudio stream instance successfully opened for input")
        return stream

    def microphones(self) -> list:
        """The input devices as {value: device_index, title}."""
        with playback.pa_lock, silence_c_stderr():
            devices = [self.pyaudio_instance.get_device_info_by_index(i)
                       for i in range(self.pyaudio_instance.get_device_count())]
        return [{"value": str(device["index"]), "title": device["name"]} for device in devices
                if device["maxInputChannels"] > 0]

    def _resolve_model_path(self) -> Path:
        candidate_paths = [
            Path(self.model_path),
            Path(PROJECT_DIR) / f"audio/input/models/vosk-model-{self.size}-{self.lang}",
            Path.cwd() / f"audio/input/models/vosk-model-{self.size}-{self.lang}",
            Path(PROJECT_DIR) / f"audio/input/models/vosk-model-small-{self.lang}",
            Path.cwd() / f"audio/input/models/vosk-model-small-{self.lang}",
            USER_DATA_DIR / f"models/vosk-model-{self.size}-{self.lang}",
            USER_DATA_DIR / f"models/vosk-model-small-{self.lang}",
        ]
        for p in candidate_paths:
            if p.exists():
                return p.resolve()
        raise FileNotFoundError(
            f"Vosk model not found for size '{self.size}' and lang '{self.lang}'. "
            f"Checked: {[str(p) for p in candidate_paths]}"
        )

    @staticmethod
    def _restricted_model_view(model_dir: Path) -> Optional[Path]:
        """
        Directory view of `model_dir` omitting `graph/Gr.fst` (only needed for free speech).
        If the model lacks `graph/words.txt` (e.g. vosk-model-small-en), extracts it once from
        `graph/Gr.fst` so Vosk can still load the word symbol table for grammar mode.
        """
        graph_dir = model_dir / "graph"
        gr_fst = graph_dir / "Gr.fst"
        if not gr_fst.is_file():
            return None

        words_txt = graph_dir / "words.txt"
        sig_parts = [str(model_dir)]
        for p in (gr_fst, words_txt):
            if p.exists():
                st = p.stat()
                sig_parts.append(f"{p.name}:{st.st_size}:{st.st_mtime_ns}")
        stamp = "|".join(sig_parts) + "\n"

        view_dir = USER_CACHE_DIR / "vosk-restricted" / model_dir.name
        meta_path = view_dir / ".source_stamp"
        try:
            if meta_path.is_file() and meta_path.read_text(encoding="utf-8") == stamp:
                if (view_dir / "graph" / "words.txt").exists():
                    return view_dir
        except OSError:
            pass

        tmp_dir = view_dir.parent / f".{model_dir.name}.{os.getpid()}.tmp"
        try:
            view_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(tmp_dir, ignore_errors=True)
            tmp_dir.mkdir(parents=True, exist_ok=True)
            for entry in os.listdir(model_dir):
                src_entry = model_dir / entry
                dst_entry = tmp_dir / entry
                if entry == "graph" and src_entry.is_dir():
                    dst_entry.mkdir(parents=True, exist_ok=True)
                    for g in os.listdir(src_entry):
                        if g == "Gr.fst" or g.startswith("Gr.fst."):
                            continue
                        os.symlink(src_entry / g, dst_entry / g)
                    if not words_txt.exists():
                        from audio.input.vosk_compiler import parse_symbol_table
                        gr_bytes = gr_fst.read_bytes()
                        pos = gr_bytes.find(b"t\xfb\xb2~")
                        if pos == -1:
                            shutil.rmtree(tmp_dir, ignore_errors=True)
                            return None
                        _, _, _, symbols, _ = parse_symbol_table(gr_bytes, pos)
                        with open(dst_entry / "words.txt", "w", encoding="utf-8") as wf:
                            for sym, key in symbols:
                                wf.write(f"{sym} {key}\n")
                else:
                    os.symlink(src_entry, dst_entry)
            meta_path_tmp = tmp_dir / ".source_stamp"
            meta_path_tmp.write_text(stamp, encoding="utf-8")
            if view_dir.exists():
                shutil.rmtree(view_dir, ignore_errors=True)
            os.replace(tmp_dir, view_dir)
            return view_dir
        except Exception as e:
            log.debug(f"Could not build restricted Vosk view for {model_dir}: {e}")
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return None

    def _load_model(self, restricted: bool = False):
        """
        Load Vosk model for speech recognition.
        When `restricted` is True, loads from a cached view without `graph/Gr.fst`.
        """
        chosen = self._resolve_model_path()
        self.model_path = str(chosen)
        load_path = self.model_path
        used_restricted = False
        if restricted:
            view = self._restricted_model_view(chosen)
            if view is not None:
                load_path = str(view)
                used_restricted = True
        if used_restricted:
            with silence_c_stderr():
                model = Model(load_path)
        else:
            model = Model(load_path)
        self._restricted_model = used_restricted
        log.info(f"Vosk model loaded from {self.model_path}")
        return model

    def _load_whisper_model(self):
        """
        Load Whisper model using faster-whisper, openai-whisper, or whisper-cli.
        """
        stt_cfg = self.config.get("audio", {}).get("stt", {})
        model_name = self.size
        # Use English-specific model for faster/better English transcription if applicable
        if self.lang == "en" and model_name in ("tiny", "base", "small", "medium"):
            model_name = f"{model_name}.en"

        device = stt_cfg.get("device", "auto")
        if device == "auto":
            try:
                import ctranslate2
                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                device = "cpu"

        compute_type = stt_cfg.get("compute_type", "default")
        if compute_type in ("default", "auto", None):
            compute_type = "int8" if device == "cpu" else "float16"

        try:
            from faster_whisper import WhisperModel
            log.info(f"Loading faster-whisper model '{model_name}' on {device} ({compute_type})...")
            try:
                # From the local cache first: going through the hub asks the network whether the model changed.
                model = WhisperModel(model_name, device=device, compute_type=compute_type, local_files_only=True)
            except Exception:
                model = WhisperModel(model_name, device=device, compute_type=compute_type)
            log.info("faster-whisper model loaded successfully")
            return ("faster-whisper", model)
        except (ImportError, Exception):
            pass

        try:
            import whisper as openai_whisper
            log.info(f"Loading openai-whisper model '{model_name}' on {device}...")
            model = openai_whisper.load_model(model_name, device=device)
            log.info("openai-whisper model loaded successfully")
            return ("openai-whisper", model)
        except (ImportError, Exception):
            pass

        if shutil.which("whisper-cli") is not None:
            log.info("Using whisper-cli (whisper.cpp) for STT")
            return ("whisper-cli", shutil.which("whisper-cli"))
        else:
            raise RuntimeError("No Whisper implementation available")

    def _init_whisper_background(self):
        with self._whisper_lock:
            if self._whisper_model is None:
                self._whisper_model = self._load_whisper_model()

    def wait_ready(self, timeout: int = 120):
        if self.backend == "whisper":
            if hasattr(self, "_whisper_thread") and self._whisper_thread and self._whisper_thread.is_alive():
                self._whisper_thread.join(timeout=timeout)
            return self._whisper_model is not None
        return True

    @property
    def whisper_model(self):
        if self._whisper_model is None:
            if hasattr(self, "_whisper_thread") and self._whisper_thread and self._whisper_thread.is_alive():
                self._whisper_thread.join()
            elif self._whisper_model is None:
                self._init_whisper_background()
        return self._whisper_model

    @staticmethod
    def _load_speaker_model():
        """
        Load speaker recognition model.
        """
        spk_path = SPK_MODEL_PATH
        if not os.path.exists(spk_path):
            alt = Path(PROJECT_DIR) / "audio/input/models/vosk-model-speaker-recognition"
            if alt.exists():
                spk_path = str(alt)
            else:
                cwd_path = Path.cwd() / "audio/input/models/vosk-model-speaker-recognition"
                if cwd_path.exists():
                    spk_path = str(cwd_path)
        spk_model = SpkModel(str(spk_path))
        log.debug("Speaker model loaded")
        return spk_model

    def _init_vad_background(self):
        try:
            self._load_vad_model()
        except Exception as e:
            log.warning(f"Background VAD init warning: {e}")

    def _load_vad_model(self):
        """
        Load voice activity detection (VAD) model.
        """
        if self._vad_model is not None:
            return self._vad_model
        from audio.input.vad import SileroVAD
        vad_path = f"{MODEL_BASE_PATH}/silero_vad.onnx"
        if not os.path.exists(vad_path):
            alt = Path(PROJECT_DIR) / "audio/input/models/silero_vad.onnx"
            if alt.exists():
                vad_path = str(alt)
            else:
                cwd_path = Path.cwd() / "audio/input/models/silero_vad.onnx"
                if cwd_path.exists():
                    vad_path = str(cwd_path)
        self._vad_model = SileroVAD(str(vad_path))
        log.debug("VAD model loaded")
        return self._vad_model

    @property
    def vad_model(self):
        if self._vad_model is None:
            if hasattr(self, "_vad_thread") and self._vad_thread and self._vad_thread.is_alive():
                self._vad_thread.join()
            if self._vad_model is None:
                self._load_vad_model()
        return self._vad_model

    def set_command_vocabulary(self, manager=None, words=None, triggers=None):
        """
        Dynamically updates the command vocabulary, hotwords, and initial prompt for Whisper.
        Also configures the WhisperVoiceCorrector with active command tree vocabulary.
        """
        vocab_words = set(words or [])
        phrases = []
        if manager is not None:
            if hasattr(manager, "get_all_vocabulary"):
                vocab = manager.get_all_vocabulary()
                vocab_words.update(vocab.get("words", []))
                phrases.extend(vocab.get("phrases", []))
            elif hasattr(manager, "_all_known_words"):
                vocab_words.update(manager._all_known_words)

        all_triggers = list(triggers or self.config.get("settings", {}).get("trigger", {}).get("triggers", ["stewart"]))
        for standard in ("стюарт", "стюард", "stewart", "steward"):
            if standard not in all_triggers:
                all_triggers.append(standard)

        if getattr(self, "corrector", None) is not None:
            self.corrector.set_vocabulary(vocab_words, triggers=all_triggers, phrases=phrases)

        # Build hotwords string for faster-whisper decoder biasing
        hotword_set = set(all_triggers)
        hotword_set.update(vocab_words)
        clean_hotwords = [w for w in hotword_set if w and len(w) >= 2]
        self.hotwords_str = " ".join(sorted(clean_hotwords))

        # Build dynamic initial prompt with triggers and sample commands
        sample_phrases = phrases[:12] if phrases else []
        if sample_phrases:
            phrase_str = ", ".join(sample_phrases)
            self.initial_prompt = f"{', '.join(all_triggers)}. {phrase_str}."
        elif self.lang == "ru":
            self.initial_prompt = f"{', '.join(all_triggers)}, закрой вкладку, открой страницу, пауза, включи музыку, сделай громче, выключи свет, поставь таймер, найди видео."
        else:
            self.initial_prompt = f"{', '.join(all_triggers)}, open tab, close tab, pause video, play music, volume up, volume down, next video, set timer, turn off lights, find video."

        if self.backend == "whisper":
            log.info(f"Updated Whisper vocabulary: {len(vocab_words)} words, {len(all_triggers)} triggers, prompt length {len(self.initial_prompt)}")

    def transcribe_whisper(self, pcm_bytes: bytes) -> str:
        """
        Transcribe raw 16kHz 16-bit mono PCM bytes using Whisper.
        Applies audio conditioning, prompt & hotwords biasing, and acoustic voice correction.
        """
        if not pcm_bytes:
            return ""

        audio_int16 = np.frombuffer(pcm_bytes, dtype=np.int16)
        audio_float32 = audio_int16.astype(np.float32) / 32768.0

        # Voice isolation: bandpass filter (80Hz-7.5kHz), Silero VAD speech masking,
        # non-speech gap attenuation, and peak/RMS AGC normalization
        audio_float32 = isolate_voice(audio_float32, vad_model=self.vad_model, sr=16000)

        model_entry = self.whisper_model
        if not model_entry:
            log.warning("Whisper model is not available or failed to load")
            return ""
        engine_type, engine = model_entry
        text = ""
        words_with_prob = []

        try:
            if engine_type == "faster-whisper":
                transcribe_kwargs = {
                    "language": self.lang,
                    "initial_prompt": getattr(self, "initial_prompt", None),
                    "beam_size": self.beam_size,
                    "temperature": 0.0,
                    "vad_filter": False,
                    "condition_on_previous_text": False,
                    "word_timestamps": True,
                }
                if getattr(self, "hotwords_str", None):
                    transcribe_kwargs["hotwords"] = self.hotwords_str

                segments, info = engine.transcribe(audio_float32, **transcribe_kwargs)
                raw_parts = []
                for seg in segments:
                    raw_parts.append(seg.text)
                    if hasattr(seg, "words") and seg.words:
                        for w in seg.words:
                            clean_w = re.sub(r"[^\w]", "", w.word).strip().lower()
                            if clean_w:
                                words_with_prob.append((clean_w, getattr(w, "probability", 1.0)))
                text = " ".join(raw_parts).strip()

            elif engine_type == "openai-whisper":
                result = engine.transcribe(
                    audio_float32,
                    language=self.lang,
                    fp16=(self.config.get("audio", {}).get("stt", {}).get("device") == "cuda"),
                    beam_size=self.beam_size,
                    temperature=0.0,
                    initial_prompt=getattr(self, "initial_prompt", None),
                    condition_on_previous_text=False,
                )
                text = result.get("text", "").strip()

            elif engine_type == "whisper-cli":
                import tempfile
                import subprocess
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                    wav_path = f.name
                try:
                    import soundfile as sf
                    sf.write(wav_path, audio_float32, 16000)
                    cmd = [engine, "-l", self.lang, "-nt", "-f", wav_path]
                    prompt = getattr(self, "initial_prompt", None)
                    if prompt:
                        cmd.extend(["-p", prompt])
                    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                    text = res.stdout.strip()
                finally:
                    if os.path.exists(wav_path):
                        os.remove(wav_path)
        except Exception as e:
            log.error(f"Whisper transcription error: {e}")
            return ""

        cleaned = re.sub(r"[^\w\s]", "", text).lower().strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if not cleaned:
            return ""

        # Post-transcription acoustic, phonetic & vocabulary alignment
        if getattr(self, "corrector", None) is not None:
            corrected = self.corrector.correct(cleaned, words_with_prob)
        else:
            corrected = cleaned
        if corrected != cleaned:
            log.info(f"Whisper transcript aligned: '{cleaned}' -> '{corrected}'")
        else:
            log.info(f"Text recognized (Whisper): '{corrected}'")
        return corrected

    def _reset_gate(self):
        self._gate_pre.clear()
        self._gate_open = False
        self._gate_quiet = 0
        self._gate_got_final = False
        self._last_partial_raw = ""
        self._last_partial_text = ""

    def _parse_partial(self, raw: str) -> str:
        if raw == self._last_partial_raw:
            return self._last_partial_text
        self._last_partial_raw = raw
        text = json.loads(raw).get("partial", "") if raw else ""
        self._last_partial_text = text
        return text

    def _extract_vosk_text(self, raw: str):
        answer = json.loads(raw)
        text = answer.get("text")
        if not text:
            return None
        if self._speaker_recognition:
            spk_sig = _load_speaker_signature(self.lang)
            if "spk" in answer and spk_sig:
                distance = cosine_dist(spk_sig, answer["spk"])
                if distance < 0.55:
                    log.info(f"Text recognized: {text}, speaker distance: {distance}")
                    return text
                log.info(f"Speaker distance ({distance}) exceeds threshold. Ignoring result.")
                return None
            return text
        log.info(f"Text recognized: {text}")
        return text

    def listen(self, data):
        """
        Listen for speech input.
        - For Vosk: gates Kaldi behind Silero VAD in silence, feeding a pre-roll on speech onset.
        - For GigaAM: see gigaam.Utterances.
        - For Whisper: detects speech activity, accumulates speech buffer, and transcribes upon silence.
        """
        if self.backend == "vosk":
            vad_model = self._vad_model
            if vad_model is None:
                result = self.process(data)
                if result:
                    yield result
                return

            score = self._vad_max_prob(data)
            if not self._gate_open:
                self._gate_pre.append(data)
                if score <= self._gate_open_threshold:
                    return
                self._gate_open = True
                self._gate_quiet = 0
                self._gate_got_final = False
                feed = list(self._gate_pre)
                self._gate_pre.clear()
            else:
                feed = (data,)
                if score > self._gate_keep_threshold:
                    self._gate_quiet = 0
                    self._gate_got_final = False
                else:
                    self._gate_quiet += 1

            results = []
            with self._rec_lock:
                rec = self.recognizer
                if rec is None:
                    return
                got_res_now = False
                for chunk in feed:
                    if rec.AcceptWaveform(chunk):
                        text = self._extract_vosk_text(rec.Result())
                        if text:
                            results.append(text)
                        got_res_now = True
                        self._gate_got_final = True
                        self._last_partial_raw = ""
                        self._last_partial_text = ""

                if not got_res_now and not self._gate_got_final and self._gate_quiet >= self._gate_final_quiet:
                    if self._parse_partial(rec.PartialResult()):
                        text = self._extract_vosk_text(rec.FinalResult())
                        if text:
                            results.append(text)
                        self._gate_got_final = True
                        self._last_partial_raw = ""
                        self._last_partial_text = ""

                if (
                    (self._gate_got_final and self._gate_quiet >= self._gate_final_quiet)
                    or self._gate_quiet >= self._gate_safety_quiet
                ):
                    self._gate_open = False
                    self._gate_quiet = 0
                    self._gate_got_final = False
                    self._last_partial_raw = ""
                    self._last_partial_text = ""

            for text in results:
                yield text
        elif self.backend == "gigaam":
            for text in self.utterances.hear(data, self.vad(data)):
                log.info(f"Text recognized: {text}")
                yield text
        elif self.backend == "whisper":
            has_voice = self.vad(data)
            chunk_samples = len(data) // 2
            chunk_duration = (chunk_samples / 16000.0) if chunk_samples > 0 else 0.064
            silence_chunks_needed = max(4, int(self.pause_threshold / chunk_duration))

            if has_voice:
                if not self.is_speaking:
                    self.is_speaking = True
                    self.silence_count = 0
                    self.speech_buffer = b"".join(self.pre_buffer) + data
                    self.pre_buffer = []
                else:
                    self.speech_buffer += data
                    self.silence_count = 0
            else:
                if self.is_speaking:
                    self.speech_buffer += data
                    self.silence_count += 1
                    if self.silence_count >= silence_chunks_needed:
                        self.is_speaking = False
                        self.silence_count = 0
                        min_bytes = int(self.min_speech_duration * 16000 * 2)
                        if len(self.speech_buffer) >= min_bytes:
                            pcm = self.speech_buffer
                            self.speech_buffer = b""
                            text = self.transcribe_whisper(pcm)
                            if text:
                                yield text
                        self.speech_buffer = b""
                else:
                    self.pre_buffer.append(data)
                    max_pre_chunks = max(6, int(0.35 / chunk_duration))
                    if len(self.pre_buffer) > max_pre_chunks:
                        self.pre_buffer.pop(0)

    @property
    def hearing(self) -> bool:
        """Whether someone was speaking in the latest chunk given to listen()."""
        if self.backend == "gigaam":
            return self.utterances.hearing
        return self._gate_open if self.backend == "vosk" else self.is_speaking

    def flush(self):
        """
        Drains all pending audio frames from the hardware microphone stream
        and resets speech buffers, silence counters, and VAD model state.
        Ensures recognition starts with clean, current audio.
        """
        if hasattr(self, "stream") and self.stream:
            try:
                available = self.stream.get_read_available()
                if available > 0:
                    self.stream.read(available, exception_on_overflow=False)
            except Exception as e:
                log.debug(f"Audio stream flush warning: {e}")

        self.speech_buffer = b""
        if hasattr(self, "pre_buffer") and isinstance(self.pre_buffer, list):
            self.pre_buffer.clear()
        self.silence_count = 0
        self.is_speaking = False
        self._reset_gate()

        if self.backend == "gigaam":
            self.utterances.reset()
        if self.backend == "vosk":
            with self._rec_lock:
                rec = getattr(self, "recognizer", None)
                if rec is not None:
                    try:
                        if hasattr(rec, "Reset"):
                            rec.Reset()
                    except Exception:
                        pass

        if hasattr(self, "_vad_model") and self._vad_model is not None:
            try:
                self._vad_model.reset_states()
            except Exception:
                pass
        log.debug("STT audio stream and internal buffers flushed.")


    def partial(self):
        """
        The transcript so far of the utterance in progress ("" between utterances), or None for Whisper, which
        transcribes whole utterances only.
        """
        if self.backend == "gigaam":
            return self.utterances.partial
        if self.backend != "vosk":
            return None
        if self._vad_model is not None and not self._gate_open:
            return ""
        with self._rec_lock:
            rec = self.recognizer
            if rec is None:
                return None
            return self._parse_partial(rec.PartialResult())

    def process(self, data):
        """
        Process audio data.
        """
        if self.backend == "vosk":
            with self._rec_lock:
                rec = self.recognizer
                if rec and rec.AcceptWaveform(data):
                    return self._extract_vosk_text(rec.Result())
        elif self.backend == "whisper":
            return self.transcribe_whisper(data)

    def check_speaker(self, data):
        if self.backend == "vosk" and self._speaker_recognition:
            spk_sig = _load_speaker_signature(self.lang)
            with self._rec_lock:
                rec = self.recognizer
                if rec and rec.AcceptWaveform(data):
                    answer = json.loads(rec.Result())
                    if "spk" in answer and spk_sig:
                        distance = cosine_dist(spk_sig, answer["spk"])
                        log.info(f"Speaker recognized with distance: {distance}")
                        return distance < 0.40
                    return True
                return False
        return True

    # -------- Voice Activity Detection --------
    def _vad_max_prob(self, data) -> float:
        if not data or len(data) < 1024:
            return 0.0
        vad_model = self.vad_model
        if vad_model is None:
            return 0.0
        audio_float32 = np.frombuffer(data, np.int16).astype(np.float32) * (1.0 / 32768.0)
        n = len(audio_float32)
        if n < 512:
            return 0.0
        max_conf = 0.0
        for i in range(0, n - 511, 512):
            conf = vad_model(audio_float32[i : i + 512], 16000)
            if conf > max_conf:
                max_conf = conf
        return max_conf

    def vad(self, data):
        """
        Detect voice activity using VAD model.
        Silero VAD requires 512 samples at 16000Hz.
        Handles arbitrary input lengths by checking 512-sample windows.
        """
        if not data or len(data) < 1024:
            return False
        vad_model = self.vad_model
        if vad_model is None:
            return False
        audio_float32 = np.frombuffer(data, np.int16).astype(np.float32) * (1.0 / 32768.0)
        n = len(audio_float32)
        if n < 512:
            return False

        threshold = self.vad_threshold
        for i in range(0, n - 511, 512):
            confidence = vad_model(audio_float32[i : i + 512], 16000)
            if confidence > threshold:
                return True
        return False

    @staticmethod
    def _grammar_json(grammar_source) -> Optional[str]:
        if grammar_source is None:
            return None
        if isinstance(grammar_source, (list, set, tuple)):
            return json.dumps(list(grammar_source), ensure_ascii=False)
        if isinstance(grammar_source, (str, Path)) and os.path.exists(str(grammar_source)):
            with open(str(grammar_source), "r", encoding="utf-8") as file:
                content = file.read().strip()
                return content or None
        if isinstance(grammar_source, str) and grammar_source.strip().startswith("["):
            return grammar_source.strip()
        log.warning(f"Invalid grammar source provided: {grammar_source}")
        return None

    def create_new_recognizer(self, grammar=None, model=None):
        """
        Initialize a new Vosk recognizer, optionally constrained by `grammar`.
        """
        target_model = model if model is not None else self.model
        if self.backend == "vosk" and target_model:
            grm_str = self._grammar_json(grammar) if grammar is not None else None
            if grm_str is not None:
                recognizer = KaldiRecognizer(target_model, 16000, grm_str)
            else:
                recognizer = KaldiRecognizer(target_model, 16000)
            if self.config.get("audio", {}).get("stt", {}).get("speaker-recognition") and self.spk_model:
                recognizer.SetSpkModel(self.spk_model)
            if grm_str is None:
                log.info("New unrestricted vosk recognizer instance created")
            return recognizer
        return None

    def switch_to_restricted(self, grammar_source):
        """Switch to restricted grammar mode immediately using the loaded model."""
        if self.backend != "vosk" or not self.model:
            return None
        with self._rec_lock:
            self._mode_gen += 1
            self.recognizer = self.create_new_recognizer(grammar=grammar_source)
            self._reset_gate()
            return self.recognizer

    def switch_to_unrestricted(self):
        """
        Switch to unrestricted free-speech mode. If only the restricted no-Gr.fst model is loaded,
        loads the full model on a background thread while keeping the restricted recognizer active,
        then swaps atomically once ready.
        """
        if self.backend != "vosk":
            return None
        with self._rec_lock:
            self._mode_gen += 1
            gen = self._mode_gen
            if not self._restricted_model and self.model is not None:
                self.recognizer = self.create_new_recognizer()
                self._reset_gate()
                return None

        def _load_full_and_swap():
            import time as _time
            t0 = _time.perf_counter()
            full_model = Model(self.model_path)
            new_rec = self.create_new_recognizer(model=full_model)
            elapsed_ms = (_time.perf_counter() - t0) * 1000.0
            with self._rec_lock:
                if self._mode_gen != gen:
                    return
                self.model = full_model
                self._restricted_model = False
                self.recognizer = new_rec
                self._reset_gate()
            log.debug(f"Swapped in full unrestricted Vosk model in {elapsed_ms:.1f} ms")

        thread = threading.Thread(target=_load_full_and_swap, daemon=True, name="Vosk-FullLoad")
        thread.start()
        return thread

    def add_vocabulary(self, words) -> int:
        """
        Adds custom words to the loaded Vosk model vocabulary and recompiles its Gr.fst / words.txt.
        Reloads the model and recognizer so the new words are recognized immediately.
        """
        if self.backend != "vosk":
            log.info("add_vocabulary is only required for Vosk backend.")
            return 0

        from audio.input.vosk_compiler import add_words_to_model
        if isinstance(words, str):
            words = [w.strip() for w in words.replace(",", " ").split() if w.strip()]

        added, total = add_words_to_model(self.model_path, words)
        if added > 0:
            restricted = self._restricted_model
            self.model = self._load_model(restricted=restricted)
            if not restricted:
                self.recognizer = self.create_new_recognizer()
            log.info(f"Recompiled Vosk model '{self.model_path}': added {added} words (total: {total})")
        return added

