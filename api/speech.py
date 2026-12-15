import contextlib
import hashlib
import logging
import threading
from typing import Optional

from audio.input.loudness import STEP, envelope
from audio.tts import TTS, playback
from audio.tts.synthesis import play_audio
from utils.constants import TTS_CACHE_DIR
from utils.system import sanitize_filename

log = logging.getLogger("API: speech")


class Speech:
    """Speaks text through the TTS engine, caching synthesized phrases on disk."""

    def __init__(self, config: dict, lang: str, runtime, events, conversations):
        self.config = config
        self.lang = lang
        self.runtime = runtime
        self.events = events
        self.conversations = conversations
        self.tts = TTS(config, lang)
        self.is_speaking = False
        self.last_spoken = ""
        self._lock = threading.Lock()
        # While the user is still talking (commands run before the utterance ended), speech is held:
        # speaking would stop the listening. say() calls are queued in `_held` until release().
        self._hold_lock = threading.Lock()
        self._held = None
        self._released = threading.Event()
        self._released.set()
        events.subscribe(self._on_setting)
        playback.on_sound = self._show_loudness

    def _on_setting(self, event):
        """Takes over a changed voice, engine or speed."""
        if event.type == "setting" and event.details["key"].startswith("audio.tts."):
            self.tts = TTS(self.config, self.lang)

    def _show_loudness(self, samples, rate):
        """Tells the desktop app how loud the sound that begins now is, all of it at once."""
        if self.is_speaking:
            self.events.publish("loudness", levels=envelope(samples, rate), step=STEP)

    def _show(self, text: str, **fields):
        """Shows what is being said in the terminal animation and the desktop app."""
        if text:
            self.last_spoken = text
        try:
            from gui.animation import set_assistant_text
            set_assistant_text(text)
        except Exception:
            pass
        self.conversations.add("assistant", text=text, **fields)

    def hold(self):
        """Queues what is said from now on until release()."""
        with self._hold_lock:
            if self._held is None:
                self._held = []
                self._released.clear()

    def release(self):
        """Says what was queued since hold(), in order."""
        with self._hold_lock:
            queued, self._held = self._held, None
            self._released.set()
        for args, kwargs in queued or []:
            self.say(*args, **kwargs)

    @contextlib.contextmanager
    def _speaking(self):
        """One sound at a time, with `is_speaking` set (the assistant does not listen to itself)."""
        with self._lock:
            self.is_speaking = True
            self.events.publish("status", speaking=True)
            try:
                yield
            finally:
                self.is_speaking = False
                self.events.publish("status", speaking=False)

    @property
    def _caching(self) -> bool:
        return self.config.get("audio", {}).get("tts", {}).get("enable-caching", True)

    def _cache_key(self, text: str, prosody, speaker) -> str:
        engine = getattr(self.tts, "engine", "supertonic")
        speaker = speaker or getattr(self.tts, "default_voice", "")
        speed = getattr(self.tts, "speed", 1.0)
        return (f"engine={engine}|{text.strip().lower()}|prosody={prosody}|speaker={speaker}"
                + (f"|speed={speed}" if speed != 1.0 else ""))

    def _cached_file(self, key: str) -> Optional[str]:
        cached_hash = self.runtime.read(f"tts:{key}")
        if cached_hash:
            cached_file = self.runtime.mkdir_cache("tts") / f"{cached_hash}.wav"
            if cached_file.exists():
                return str(cached_file)
        return None

    def _new_cache_file(self, key: str) -> str:
        phrase_hash = hashlib.sha256(key.encode()).hexdigest()
        self.runtime.write(f"tts:{key}", phrase_hash)
        return str(self.runtime.mkdir_cache("tts") / sanitize_filename(f"{phrase_hash}.wav"))

    def say_sync(self, text: str, no_audio=False, prosody=94, speaker=None, cache=True, **fields):
        """
        Synthesizes and plays `text`, returning when playback has finished. `cache=False`: a one-off text.
        `fields`: more of its message in the conversation.
        """
        if not text:
            return
        self._released.wait()
        text = self.tts.parse_config_answers(text)
        self._show(text, **fields)
        if not self.tts.active:
            log.debug(f"No sound: {text}")
            return

        with self._speaking():
            if not (cache and self._caching):
                self.tts.say(text=text, no_audio=no_audio, prosody=prosody, speaker=speaker)
                return
            key = self._cache_key(text, prosody, speaker)
            cached_file = self._cached_file(key)
            if cached_file:
                play_audio(cached_file)
            else:
                path = self._new_cache_file(key)
                self.tts.say(text=text, path=path, no_audio=no_audio, prosody=prosody, speaker=speaker)

    def play_sound(self, path: str):
        """Plays a sound file after any speech in progress, returning when it has finished."""
        self._released.wait()
        with self._speaking():
            play_audio(path)

    def say(self, text: str, no_audio=False, prosody=94, speaker=None):
        """Speaks `text` in a background thread."""
        if not text:
            return
        with self._hold_lock:
            if self._held is not None:
                self._held.append(((text,), {"no_audio": no_audio, "prosody": prosody, "speaker": speaker}))
                return
        text = self.tts.parse_config_answers(text)
        self._show(text)
        if not self.tts.active:
            log.debug(f"No sound: {text}")
            return

        if self._caching:
            key = self._cache_key(text, prosody, speaker)
            cached_file = self._cached_file(key)
            if cached_file:
                log.debug(f"Using cached tts file {cached_file} for text: {text}")
                self._speak_in_thread(play_audio, cached_file)
                return
            path = self._new_cache_file(key)
        else:
            TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            path = str(TTS_CACHE_DIR / "audio.wav")

        self._speak_in_thread(self.tts.say, text=text, path=path, no_audio=no_audio, prosody=prosody, speaker=speaker)

    def _speak_in_thread(self, func, *args, **kwargs):
        def run():
            with self._speaking():
                func(*args, **kwargs)
        threading.Thread(target=run, daemon=True, name="TTS").start()
