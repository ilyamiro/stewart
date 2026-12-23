"""
Audio output.

Sound goes through one shared PortAudio instance, which starts playing within a few milliseconds; starting
a player process (paplay and the like) costs 50-150 ms per sound. Those players remain the fallback when
PortAudio cannot be used. The same PortAudio instance serves the microphone, because PortAudio must not be
initialized from two threads at once.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
from typing import TYPE_CHECKING

from utils.system import silence_c_stderr

if TYPE_CHECKING:
    import numpy as np

log = logging.getLogger("tts.playback")

# Guards PortAudio initialization and opening/closing streams, which PortAudio does not make thread-safe.
pa_lock = threading.RLock()
_pa = None
_pa_failed = False
on_sound = None  # called with each chunk (samples, rate) the moment it begins to play; it must return at once
on_start = None  # called the moment a sound begins to play; it must return at once


def portaudio():
    """The shared pyaudio.PyAudio instance, created on first use; None when PortAudio is unavailable."""
    global _pa, _pa_failed
    with pa_lock:
        if _pa is None and not _pa_failed:
            try:
                with silence_c_stderr():
                    import pyaudio
                    _pa = pyaudio.PyAudio()
            except Exception as e:
                _pa_failed = True
                log.warning(f"PortAudio unavailable, playing sound through external players: {e}")
        return _pa


def reset():
    """Forgets PortAudio, which only knows the devices there were when it was initialized."""
    global _pa, _pa_failed
    with pa_lock:
        if _pa is not None:
            _pa.terminate()
        _pa, _pa_failed = None, False


def prepare():
    """Initializes PortAudio in the background, so the first sound does not wait for it."""
    threading.Thread(target=portaudio, daemon=True, name="PortAudio-Init").start()


def reaches_microphone() -> bool:
    """Whether the microphone hears what is played now: not if it goes to headphones or is muted. If unknown, it does."""
    try:
        sink, sinks = (subprocess.run(["pactl", *command], capture_output=True, text=True, timeout=2, check=True,
                                      env={**os.environ, "LC_ALL": "C"}).stdout
                       for command in (["get-default-sink"], ["-f", "json", "list", "sinks"]))
        output = next(output for output in json.loads(sinks) if output["name"] == sink.strip())
    except (OSError, subprocess.SubprocessError, ValueError, StopIteration) as e:
        log.debug(f"Unknown where the sound goes: {e!r}")
        return True
    port = next((port.get("type") for port in output["ports"] if port["name"] == output["active_port"]), None)
    return not (output["mute"] or port in ("Headphones", "Headset")
                or output["properties"].get("device.form_factor") in ("headphone", "headset"))


class OutputStream:
    """
    Plays float32 PCM chunks (shape (frames,) or (frames, channels)) in order as they are written.
    write() only queues a chunk, so the caller can produce the next one while this one plays;
    close() returns once everything written has been played. Raises RuntimeError when no stream opens.
    """

    def __init__(self, rate: int, channels: int = 1):
        pa = portaudio()
        if pa is None:
            raise RuntimeError("PortAudio is unavailable")
        import pyaudio
        with pa_lock, silence_c_stderr():
            self._stream = pa.open(format=pyaudio.paFloat32, channels=channels, rate=int(rate), output=True)
        self._rate = int(rate)
        self._queue = queue.Queue()
        self._thread = threading.Thread(target=self._play, daemon=True, name="Audio-Out")
        self._thread.start()

    def _play(self):
        failed = started = False
        while True:
            chunk = self._queue.get()
            if chunk is None:
                break
            if failed:
                continue
            if not started and on_start is not None:
                on_start()
            started = True
            if on_sound is not None:
                on_sound(chunk, self._rate)
            try:
                self._stream.write(chunk.tobytes())
            except Exception as e:
                failed = True
                log.error(f"Audio output error: {e}")
        try:
            self._stream.stop_stream()  # returns once the buffered audio has been played
        except Exception:
            pass
        with pa_lock:
            try:
                self._stream.close()
            except Exception:
                pass

    def write(self, samples: np.ndarray):
        if len(samples):
            import numpy as np

            self._queue.put(np.ascontiguousarray(samples, dtype=np.float32))

    def close(self):
        self._queue.put(None)
        self._thread.join()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def play_audio(path: str) -> None:
    """Plays an audio file and returns when it has finished."""
    if not os.path.exists(path):
        return
    if _play_portaudio(path):
        return
    _play_external(path)


def _play_portaudio(path: str) -> bool:
    if portaudio() is None:
        return False
    try:
        import soundfile as sf
        data, rate = sf.read(path, dtype="float32", always_2d=True)
    except Exception:
        return False  # a format soundfile cannot read: leave it to the external players
    try:
        stream = OutputStream(rate, channels=data.shape[1])
    except Exception as e:
        log.debug(f"Could not open an audio output stream ({e}), using an external player")
        return False
    with stream:
        stream.write(data)
    return True


def _play_external(path: str) -> None:
    if on_start is not None:
        on_start()
    if sys.platform == "linux":
        for player in ["pw-play", "paplay", "aplay", "mpv"]:
            try:
                cmd = ["mpv", "--no-video", "--really-quiet", path] if player == "mpv" else [player, path]
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except (subprocess.CalledProcessError, FileNotFoundError):
                continue
    elif sys.platform == "darwin":
        try:
            subprocess.run(["afplay", path], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    elif sys.platform == "win32":
        try:
            import playsound
            playsound.playsound(path)
        except Exception:
            pass
