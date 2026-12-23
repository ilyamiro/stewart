"""Speaking: the TTS engine, the cache of spoken phrases, and holding speech while the user talks.
"""
import contextlib
import hashlib
import logging
import os
import queue
import re
import threading

from audio.input.loudness import STEP, envelope
from audio.tts import TTS, playback
from audio.tts.playback import play_audio
from utils.system import free_memory

log = logging.getLogger("API: speech")


KEPT = 30  # seconds without speaking after which the voice is let go of while Stewart sleeps


def tidy(text: str) -> str:
    """`text` with one period where there were several and single spaces: "..., сэр.. Чем ..." is "..., сэр. Чем ..."."""
    return re.sub(r"\s+", " ", re.sub(r"\.{2,}", ".", text)).strip()


class Speech:
    """Speaks text through the TTS engine, caching synthesized phrases on disk."""

    def __init__(self, config: dict, lang: str, runtime, events, conversations, resting=False):
        """`resting`: as after rest(), the voice is not loaded yet."""
        self.config = config
        self.lang = lang
        self.runtime = runtime
        self.events = events
        self.conversations = conversations
        self._resting = resting
        self.tts = TTS(config, lang, load=not resting)
        self.is_speaking = False  # also while the voice is still being made
        self.deaf = False  # while the microphone hears Stewart itself
        self._echoes = True  # whether it would hear the sound being played
        self.last_spoken = ""
        # While the user is still talking (commands run before the utterance ended), speech is held:
        # speaking would stop the listening. say() calls are queued in `_held` until release().
        self._hold_lock = threading.Lock()
        self._held = None
        self._released = threading.Event()
        self._released.set()
        self._queue = queue.Queue()
        threading.Thread(target=self._speak_queued, daemon=True, name="TTS").start()
        events.subscribe(self._on_setting)
        playback.on_sound = self._show_loudness
        playback.on_start = self._sound_begins

    def _on_setting(self, event):
        """Takes over a changed voice, engine or speed."""
        if event.type == "setting" and event.details["key"].startswith("audio.tts."):
            self.tts = TTS(self.config, self.lang, load=not self._resting)
            threading.Thread(target=free_memory, daemon=True, name="TTS-Free").start()  # of the voice until now

    def rest(self):
        """Lets go of the voice once nothing was said for KEPT seconds, until wake(); if something is, it is loaded again."""
        self._resting = True
        self._queue.put(None)

    def wake(self):
        """Loads the voice, before it is needed."""
        self._resting = False
        self.tts.load()

    def _show_loudness(self, samples, rate):
        """Tells the desktop app how loud the sound that begins now is, all of it at once."""
        if self.is_speaking:
            self.events.publish("loudness", levels=envelope(samples, rate), step=STEP)

    def _sound_begins(self):
        if self.is_speaking and self._echoes:
            self.deaf = True
            self.events.publish("status", deaf=True)

    def _show(self, text: str, **fields):
        """Shows what is being said in the desktop app and the terminal (gui/terminal.py)."""
        if text:
            self.last_spoken = text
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
        """`is_speaking` set while a sound is made and plays, and `deaf` from when it is heard, if the microphone hears it."""
        self._echoes = playback.reaches_microphone()
        self.is_speaking = True
        self.events.publish("status", speaking=True)
        try:
            yield
        finally:
            self.is_speaking = self.deaf = False
            self.events.publish("status", speaking=False, deaf=False)

    @property
    def _caching(self) -> bool:
        return self.config.get("audio", {}).get("tts", {}).get("enable-caching", True)

    def _cache_key(self, text: str, prosody, speaker) -> str:
        engine = getattr(self.tts, "engine", "supertonic")
        speaker = speaker or getattr(self.tts, "default_voice", "")
        speed = getattr(self.tts, "speed", 1.0)
        return (f"engine={engine}|{text.strip().lower()}|prosody={prosody}|speaker={speaker}"
                + (f"|speed={speed}" if speed != 1.0 else ""))

    def _cache_file(self, key: str) -> str:
        """Where the phrase of `key` is kept, whether it is there yet or not."""
        return str(self.runtime.mkdir_cache("tts") / f"{hashlib.sha256(key.encode()).hexdigest()}.wav")

    def say_sync(self, text: str, no_audio=False, prosody=94, speaker=None, cache=True, **fields):
        """
        Synthesizes and plays `text` after what is being said, returning when playback has finished. `cache=False`: a
        one-off text. `fields`: more of its message in the conversation.
        """
        if not text:
            return
        self._released.wait()
        text = tidy(text)
        self._show(text, **fields)
        if not self.tts.active:
            log.debug(f"No sound: {text}")
            return
        path = self._cache_file(self._cache_key(text, prosody, speaker)) if cache and self._caching else None
        self._queued(self._speak, text, path, no_audio=no_audio, prosody=prosody, speaker=speaker).wait()

    def play_sound(self, path: str):
        """Plays a sound file after what is being said, returning when it has finished."""
        self._released.wait()
        self._queued(play_audio, path).wait()

    def say(self, text: str, no_audio=False, prosody=94, speaker=None, cache=True, ended=None, **fields):
        """Speaks `text` as say_sync() does, but without waiting for it; `ended()` is called once it was said."""
        if not text:
            return
        with self._hold_lock:
            if self._held is not None:
                self._held.append(((text,), {"no_audio": no_audio, "prosody": prosody, "speaker": speaker, "cache": cache,
                                             "ended": ended, **fields}))
                return
        text = tidy(text)
        self._show(text, **fields)
        if not self.tts.active:
            log.debug(f"No sound: {text}")
            if ended:
                ended()
            return
        path = self._cache_file(self._cache_key(text, prosody, speaker)) if cache and self._caching else None

        def speak():
            try:
                self._speak(text, path, no_audio=no_audio, prosody=prosody, speaker=speaker)
            finally:
                if ended:
                    ended()
        self._queued(speak)

    def _speak(self, text, path, **options):
        """Plays the phrase kept at `path`, or synthesizes it there (None: not kept) and plays it."""
        if path and os.path.exists(path):
            log.debug(f"Using cached tts file {path} for text: {text}")
            play_audio(path)
        else:
            self.tts.say(text=text, path=path, **options)

    def _queued(self, func, *args, **kwargs) -> threading.Event:
        """Has the speaker thread call `func` after what is queued before it. Returns an event set once it ended."""
        done = threading.Event()
        self._queue.put((func, args, kwargs, done))
        return done

    def _speak_queued(self):
        """Plays the sounds queued, one after another, in the order they came."""
        while True:
            try:
                queued = self._queue.get(timeout=KEPT if self._resting and self.tts.loaded else None)
            except queue.Empty:
                if self._resting:
                    self.tts.unload()
                continue
            if queued is None:  # rest(): how long to wait has changed
                continue
            func, args, kwargs, done = queued
            try:
                with self._speaking():
                    func(*args, **kwargs)
            except Exception:
                log.exception("Could not speak")
            finally:
                done.set()
