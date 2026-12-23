"""
Speech recognition: the microphone and voice activity detection (STT), and the recognizers it hands the sound to,
Vosk's (VoskRecognizer) or that of a model that takes whole utterances (UtteranceRecognizer).
"""
import ast
import collections
import functools
import json
import logging
import os
import shutil
import threading
from concurrent.futures import Future
from pathlib import Path
from typing import Optional

import numpy as np

from audio.input import asleep, gigaam, utterances
from audio.tts import playback
from utils.constants import PROJECT_DIR, USER_CACHE_DIR, USER_DATA_DIR
from utils.system import free_memory, silence_c_stderr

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

log = logging.getLogger("stt")

SPK_MODEL_PATH = f"{PROJECT_DIR}/audio/input/models/vosk-model-speaker-recognition"
MODEL_BASE_PATH = f"{PROJECT_DIR}/audio/input/models"
LOADING = 20  # seconds for which what was said waits for the model: longer ones are downloads, and it would come too late


@functools.lru_cache(maxsize=16)
def _load_speaker_signature(lang: str):
    """The voice signature of the user's speaker recognition for `lang`, or None."""
    candidate_paths = [
        USER_DATA_DIR / f"vectors/{lang}.txt",
        Path(PROJECT_DIR) / f"audio/input/vectors/{lang}.txt"
    ]
    for path in candidate_paths:
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as file:
                    return ast.literal_eval(file.read().replace("\n", ""))
            except Exception as e:
                log.warning(f"Error loading speaker vector from {path}: {e}")
    return None


def cosine_dist(x, y):
    """
    Calculate cosine similarity distance.

    Returns value between 0 and 1 for speaker matching.
    """
    return 1 - np.dot(np.array(x), np.array(y)) / (np.linalg.norm(x) * np.linalg.norm(y))


def _vosk_path(size: str, lang: str) -> Path:
    """The directory of Vosk's model of that size for `lang`, or its small one."""
    candidate_paths = [
        Path(MODEL_BASE_PATH) / f"vosk-model-{size}-{lang}",
        Path.cwd() / f"audio/input/models/vosk-model-{size}-{lang}",
        Path(MODEL_BASE_PATH) / f"vosk-model-small-{lang}",
        Path.cwd() / f"audio/input/models/vosk-model-small-{lang}",
        USER_DATA_DIR / f"models/vosk-model-{size}-{lang}",
        USER_DATA_DIR / f"models/vosk-model-small-{lang}",
    ]
    for path in candidate_paths:
        if path.exists():
            return path.resolve()
    raise FileNotFoundError(
        f"Vosk model not found for size '{size}' and lang '{lang}'. "
        f"Checked: {[str(path) for path in candidate_paths]}"
    )


class VoskRecognizer:
    """
    Vosk, which transcribes while it hears. In silence only Silero VAD runs; Kaldi receives a 10-chunk (0.64 s) pre-roll
    once speech is detected and closes after trailing silence. It can be held to a grammar (restricted mode) and to the
    user's voice (speaker recognition).
    """

    def __init__(self, lang: str, config: dict, vad):
        if Model is None:
            raise RuntimeError("Speech recognition needs vosk")
        self.lang = lang
        self.config = config
        self._vad = vad
        stt_config = config.get("audio", {}).get("stt", {})
        vosk_model = stt_config.get("vosk_model") or stt_config.get("model")
        self.size = "small" if not vosk_model or vosk_model in ("tiny", "base", "medium", "large") else vosk_model
        vad_threshold = float(stt_config.get("vad_threshold", 0.5))
        self._speaker_recognition = bool(stt_config.get("speaker-recognition", False))

        self._gate_open_threshold = min(vad_threshold, 0.25)
        self._gate_keep_threshold = min(vad_threshold * 0.5, 0.15)
        self._gate_final_quiet = 16
        self._gate_safety_quiet = 40
        self._gate_pre = collections.deque(maxlen=10)
        self._gate_open = False
        self._gate_quiet = 0
        self._gate_got_final = False
        self._last_partial_raw = ""
        self._last_partial_text = ""

        self._rec_lock = threading.Lock()
        self._mode_gen = 0
        restricted = bool(stt_config.get("speech-mode-restricted", False))
        self.model_path = str(_vosk_path(self.size, self.lang))
        self.model, self._restricted_model = self._load_model(self.model_path, restricted)
        self.spk_model = self._load_speaker_model() if self._speaker_recognition else None
        # In restricted mode the App builds the grammar recognizer directly once the command
        # set is loaded, avoiding a throwaway unrestricted recognizer (~40 ms + RAM).
        self.recognizer = None if restricted else self.create_new_recognizer()
        log.info(f"Initialized Vosk STT engine (model: {self.size}, lang: {self.lang})")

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
        stamp_parts = [str(model_dir)]
        for path in (gr_fst, words_txt):
            if path.exists():
                stat = path.stat()
                stamp_parts.append(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}")
        stamp = "|".join(stamp_parts) + "\n"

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
                    for graph_file in os.listdir(src_entry):
                        if graph_file == "Gr.fst" or graph_file.startswith("Gr.fst."):
                            continue
                        os.symlink(src_entry / graph_file, dst_entry / graph_file)
                    if not words_txt.exists():
                        from audio.input.vosk_compiler import parse_symbol_table
                        gr_bytes = gr_fst.read_bytes()
                        pos = gr_bytes.find(b"t\xfb\xb2~")
                        if pos == -1:
                            shutil.rmtree(tmp_dir, ignore_errors=True)
                            return None
                        _, _, _, symbols, _ = parse_symbol_table(gr_bytes, pos)
                        with open(dst_entry / "words.txt", "w", encoding="utf-8") as words_file:
                            for symbol, key in symbols:
                                words_file.write(f"{symbol} {key}\n")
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

    @classmethod
    def _load_model(cls, path: str, restricted: bool = False) -> tuple:
        """
        (Vosk's model in `path`, whether it is without `graph/Gr.fst`): with `restricted` it is loaded from a cached view
        without it, for grammars only.
        """
        view = cls._restricted_model_view(Path(path)) if restricted else None
        if view is not None:
            with silence_c_stderr():
                model = Model(str(view))
        else:
            model = Model(path)
        log.info(f"Vosk model loaded from {path}")
        return model, view is not None

    @classmethod
    def with_grammar(cls, lang: str, grammar: str):
        """A recognizer of Vosk itself, of its small model for `lang`, which only knows the words of `grammar`."""
        if Model is None:
            raise RuntimeError("Listening for the wake word alone needs vosk")
        model, _ = cls._load_model(str(_vosk_path("small", lang)), restricted=True)
        with silence_c_stderr():  # it says which of the words it does not know
            return KaldiRecognizer(model, 16000, grammar)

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

    def _reset_gate(self):
        self._gate_pre.clear()
        self._gate_open = False
        self._gate_quiet = 0
        self._gate_got_final = False
        self._forget_partial()

    def _forget_partial(self):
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
        """The transcripts of what was said up to `data`: Kaldi is fed only once Silero VAD hears speech, with a
        pre-roll."""
        if self._vad is None:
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
                    self._forget_partial()

            if not got_res_now and not self._gate_got_final and self._gate_quiet >= self._gate_final_quiet:
                if self._parse_partial(rec.PartialResult()):
                    text = self._extract_vosk_text(rec.FinalResult())
                    if text:
                        results.append(text)
                    self._gate_got_final = True
                    self._forget_partial()

            if (
                (self._gate_got_final and self._gate_quiet >= self._gate_final_quiet)
                or self._gate_quiet >= self._gate_safety_quiet
            ):
                self._gate_open = False
                self._gate_quiet = 0
                self._gate_got_final = False
                self._forget_partial()

        for text in results:
            yield text

    transcribing = False  # it transcribes while it hears

    @property
    def hearing(self) -> bool:
        return self._gate_open

    def reset(self):
        """Forgets the utterance in progress."""
        self._reset_gate()
        with self._rec_lock:
            if self.recognizer is not None:
                try:
                    self.recognizer.Reset()
                except Exception:
                    pass

    def partial(self):
        """The transcript so far of the utterance in progress ("" between utterances)."""
        if self._vad is not None and not self._gate_open:
            return ""
        with self._rec_lock:
            rec = self.recognizer
            if rec is None:
                return None
            return self._parse_partial(rec.PartialResult())

    def process(self, data):
        """The transcript that `data` ends, without the VAD gate."""
        with self._rec_lock:
            rec = self.recognizer
            if rec and rec.AcceptWaveform(data):
                return self._extract_vosk_text(rec.Result())

    def set_vocabulary(self, manager, triggers):
        """Vosk is held to the commands' words by a grammar instead, see switch_to_restricted()."""

    def _vad_max_prob(self, data) -> float:
        if not data or len(data) < 1024:
            return 0.0
        vad_model = self._vad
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
        if target_model:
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
        if not self.model:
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


class UtteranceRecognizer:
    """
    GigaAM, Parakeet or Whisper: `transcribe` turns a whole utterance into text, on a worker thread (see utterances.Utterances),
    with partial transcripts only if `partials` (Whisper on a processor is too slow for them).
    """

    def __init__(self, transcribe, vad, pause: float, shortest: float, partials: bool):
        self.transcribe = transcribe
        self._vad = vad
        self.utterances = utterances.Utterances(transcribe, pause, shortest, partials)

    def listen(self, data):
        for text in self.utterances.hear(data, self._vad(data)):
            log.info(f"Text recognized: {text}")
            yield text

    @property
    def hearing(self) -> bool:
        return self.utterances.hearing

    @property
    def transcribing(self) -> bool:
        return self.utterances.transcribing

    def reset(self):
        self.utterances.reset()

    def partial(self):
        """The transcript so far of the utterance in progress ("" between utterances), or None without partials."""
        return self.utterances.partial

    def set_vocabulary(self, manager, triggers):
        if hasattr(self.transcribe, "set_vocabulary"):
            self.transcribe.set_vocabulary(manager, triggers)

    def switch_to_restricted(self, grammar_source):
        return None

    def switch_to_unrestricted(self):
        return None


class STT:
    """
    The microphone, Silero VAD, and the recognizer of the backend chosen (`audio.stt.backend`): VoskRecognizer, or an
    UtteranceRecognizer for GigaAM, Parakeet and Whisper. Both have listen(), hearing, partial() and the grammar
    switches, which only Vosk has a use for. While Stewart sleeps, rest() to wake(), a SleepingRecognizer takes the place
    of the latter, whose model is not loaded then.
    """

    def __init__(self, lang: str, config: dict, say=lambda key, **values: None, resting=False):
        """
        say(key, **values) tells the user `answers.<key>` of the language file, such as that the model chosen is
        being downloaded, or could not be loaded and Vosk listens instead. `resting`: no model is loaded until rest() or wake().
        """
        self.config = config
        stt_config = self.config.get("audio", {}).get("stt", {})
        if pyaudio is None:
            raise RuntimeError("Speech recognition needs pyaudio")
        self.lang = lang
        self._say = say
        self.vad_threshold = float(stt_config.get("vad_threshold", 0.5))

        self.pyaudio_instance = playback.portaudio()  # shared with audio output
        if self.pyaudio_instance is None:
            raise RuntimeError("PortAudio could not be initialized")
        self.stream = self._initialize_audio_stream()

        self._vad_model = None
        self._load_vad_model()
        self._spotter = None
        self._partials = False  # whether the model is fast enough for partial transcripts, once it was loaded
        self._loading = None  # the future of the function that transcribes, while it is wanted
        self._manager, self._triggers = None, []

        backend = str(stt_config.get("backend") or "vosk").lower()
        if backend not in ("vosk", *self._loaders()):
            log.error(f"There is no speech recognition '{backend}', using Vosk instead")
            backend = "vosk"
        elif backend == "gigaam" and lang != "ru":
            backend = "vosk"
        self.backend = backend
        self.recognizer = None
        if backend == "vosk":
            self._use_vosk()
        elif not resting:
            self._load_backend()

    def _loaders(self) -> dict:
        """The models that take whole utterances: backend -> (its name, the function that loads it)."""
        return {"gigaam": ("GigaAM", gigaam.load), "parakeet": ("Parakeet", self._load_parakeet),
                "whisper": ("Whisper", self._load_whisper)}

    def _use_vosk(self):
        self.backend = "vosk"
        self.recognizer = VoskRecognizer(self.lang, self.config, self._vad_model)

    def _load_backend(self):
        """Loads the model of the backend and listens with it, or with Vosk if it cannot be loaded."""
        transcriber = self._load(*self._loaders()[self.backend])
        if transcriber:
            self._partials = getattr(transcriber, "fast", True)
            self.recognizer = self._utterances(transcriber, self._partials)
            log.info(f"Initialized {self.backend} STT engine")
        else:
            self._use_vosk()

    def _utterances(self, transcribe, partials: bool) -> UtteranceRecognizer:
        stt_config = self.config.get("audio", {}).get("stt", {})
        return UtteranceRecognizer(transcribe, self.vad, float(stt_config.get("pause_threshold", 0.8)),
                                   float(stt_config.get("min_speech_duration", 0.25)), partials)

    def rest(self, called):
        """
        Listens for the wake word only, until wake(): lets go of the model, except Vosk's, which is small. Then listen()
        gives what called(text) finds a wake word in.
        """
        if self.backend == "vosk":
            return
        try:
            if self._spotter is None:
                self._spotter = asleep.Spotter(self.lang, self.voice, self._triggers, self._manager.get_all_vocabulary(),
                                               VoskRecognizer.with_grammar)
        except Exception:
            log.exception("Cannot listen for the wake word alone, the speech recognition stays loaded")
            if self.recognizer is None:
                self._load_backend()
            return
        self._spotter.reset()
        self.recognizer = asleep.SleepingRecognizer(self._spotter, self._open, self._let_go, called)
        self._let_go()

    def wake(self):
        """Listens to everything again, after rest(), or at first if it was made `resting`; the model loads meanwhile."""
        if self.recognizer is None or isinstance(self.recognizer, asleep.SleepingRecognizer):
            self.recognizer = self.recognizer and self.recognizer.awake or self._open()
            self.recognizer.utterances.partials = self._partials

    def _open(self) -> UtteranceRecognizer:
        """
        The recognizer of the backend, without partial transcripts, whose model is loaded meanwhile: what it hears until
        then is transcribed after.
        """
        loading = self._loading = Future()
        self._vad_model.reset_states()
        recognizer = self._utterances(lambda pcm: loading.result(LOADING)(pcm), partials=False)

        def load():
            transcriber = self._load(*self._loaders()[self.backend])
            if transcriber is None:
                loading.set_result(lambda pcm: "")
                self._use_vosk()
                if self.recognizer.recognizer is None:  # there is no grammar for it
                    self.recognizer.switch_to_unrestricted()
                return
            if hasattr(transcriber, "set_vocabulary"):
                transcriber.set_vocabulary(self._manager, self._triggers)
            self._partials = getattr(transcriber, "fast", True)
            if self.recognizer is recognizer:  # it is awake already
                recognizer.utterances.partials = self._partials
            loading.set_result(transcriber)
            if self._loading is not loading:  # nobody waited for it
                self._free()
        threading.Thread(target=load, daemon=True, name="STT-Load").start()
        return recognizer

    def _let_go(self):
        self._loading = None
        self._free()

    @staticmethod
    def _free():
        threading.Thread(target=free_memory, daemon=True, name="STT-Free").start()

    def _load(self, name, load):
        """What load() returns, or None (then Vosk listens instead), e.g. without the internet to download the model."""
        try:
            return load()
        except Exception:
            log.exception(f"{name} could not be loaded, using Vosk instead")
            self._say("stt_failed", engine=name)
            return None

    def _load_parakeet(self):
        from audio.input.parakeet import Parakeet
        return Parakeet(self.lang, downloading=lambda: self._say("stt_downloading", engine="Parakeet"))

    def _load_whisper(self):
        from audio.input.whisper import Whisper
        return Whisper(self.lang, self.config,
                       downloading=lambda model: self._say("stt_downloading", engine="Whisper"))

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

    @staticmethod
    def _vad_path() -> str:
        vad_path = f"{MODEL_BASE_PATH}/silero_vad.onnx"
        if not os.path.exists(vad_path):
            alt = Path(PROJECT_DIR) / "audio/input/models/silero_vad.onnx"
            if alt.exists():
                vad_path = str(alt)
            else:
                cwd_path = Path.cwd() / "audio/input/models/silero_vad.onnx"
                if cwd_path.exists():
                    vad_path = str(cwd_path)
        return vad_path

    def _load_vad_model(self):
        """
        Load voice activity detection (VAD) model.
        """
        if self._vad_model is not None:
            return self._vad_model
        from audio.input.vad import SileroVAD
        self._vad_model = SileroVAD(self._vad_path())
        log.debug("VAD model loaded")
        return self._vad_model

    @property
    def vad_model(self):
        if self._vad_model is None:
            self._load_vad_model()
        return self._vad_model

    def set_command_vocabulary(self, manager, triggers):
        """Biases Whisper towards the wake words and the words of the commands of `manager`."""
        self._manager, self._triggers = manager, list(triggers)
        if self.recognizer is not None:
            self.recognizer.set_vocabulary(manager, self._triggers)

    def listen(self, data):
        """The transcripts of what was said, as `data`, the latest chunk of the microphone, ends them."""
        return self.recognizer.listen(data)

    @property
    def hearing(self) -> bool:
        """Whether someone was speaking in the latest chunk given to listen()."""
        return self.recognizer.hearing

    @property
    def transcribing(self) -> bool:
        """Whether something said is over but not given by listen() yet."""
        return self.recognizer.transcribing

    def partial(self):
        """
        The transcript so far of the utterance in progress ("" between utterances), or None without partial
        transcripts (Whisper on a processor).
        """
        return self.recognizer.partial()

    def switch_to_restricted(self, grammar_source):
        return self.recognizer.switch_to_restricted(grammar_source)

    def switch_to_unrestricted(self):
        return self.recognizer.switch_to_unrestricted() if self.recognizer is not None else None

    def drain(self):
        """Drops what the microphone has recorded and nobody has read yet."""
        try:
            available = self.stream.get_read_available()
            if available > 0:
                self.stream.read(available, exception_on_overflow=False)
        except Exception as e:
            log.debug(f"Audio stream flush warning: {e}")

    def flush(self):
        """
        Drains the microphone and forgets the utterance in progress and the VAD's state, so that recognition starts with
        clean, current audio.
        """
        self.drain()
        self.recognizer.reset()
        if self._vad_model is not None:
            try:
                self._vad_model.reset_states()
            except Exception:
                pass
        log.debug("STT audio stream and internal buffers flushed.")

    def voice(self, data) -> float:
        """How certain Silero VAD is that there is speech in `data`, by its 512-sample windows."""
        audio_float32 = np.frombuffer(data, np.int16).astype(np.float32) * (1.0 / 32768.0)
        return max((self.vad_model(audio_float32[i:i + 512], 16000) for i in range(0, len(audio_float32) - 511, 512)),
                   default=0.0)

    def vad(self, data) -> bool:
        """Whether there is speech in `data`."""
        return self.voice(data) > self.vad_threshold
