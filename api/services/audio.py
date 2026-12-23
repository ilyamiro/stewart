"""Media playback with mpv, and its equalizer.
"""
import logging
import os

log = logging.getLogger("service: audio")

PLAYER_SOCKET = "/tmp/mpv-socket"  # through which other processes, as `stewart --soundcloud`, stop the player

EQUALIZER_FREQUENCIES = [
    20, 30, 40, 50, 60, 70, 80, 100, 120, 140, 160, 180, 200, 250, 300, 350, 400, 450, 500,
    600, 700, 800, 900, 1000, 1500, 2000, 2500, 3000, 3500, 4000, 5000, 6000, 7000, 8000,
    9000, 10000, 12000, 14000, 16000, 18000, 20000,
]


class AudioService:
    """Media playback through a lazily created mpv player."""

    def __init__(self):
        self._player = None
        self.equalizer_values = [
            {"frequency": f, "width": 80, "gain": 0.0, "width_type": "h"} for f in EQUALIZER_FREQUENCIES
        ]

    @property
    def player(self):
        if self._player is None:
            try:
                import mpv
                self._player = mpv.MPV(
                    ytdl=True,
                    input_default_bindings=True,
                    video=False,
                    input_ipc_server=PLAYER_SOCKET
                )
            except Exception as e:
                log.error(f"Failed to initialize MPV player: {e}")
        return self._player

    def update_equalizer(self, bands=None):
        """Applies equalizer bands (dicts with frequency/width/gain), or clears the equalizer when empty."""
        if not self.player:
            log.error("MPV player not initialized")
            return

        if not bands:
            try:
                self.player.command('af', 'clr', '')
                log.info("Equalizer reset to default settings")
            except Exception as e:
                log.error(f"Failed to reset equalizer: {e}")
            return

        try:
            for band in bands:
                eq_filter = (
                    f"equalizer=f={band.get('frequency')}:width_type={band.get('width_type', 'h')}"
                    f":w={band.get('width', 80)}:g={band.get('gain', 0.0)}"
                )
                self.player.command("af", "add", eq_filter)
        except Exception as e:
            log.error(f"Failed to apply equalizer settings: {e}")

    def stream(self, value):
        """Streams audio from a URL or path."""
        if not self.player:
            log.error("MPV player not initialized")
            return
        try:
            self.player.stop()
            self.player.pause = False
            self.player.play(value)
        except Exception as e:
            log.error(f"Error streaming {value}: {e}")

    def play(self, path: str):
        """Plays a local sound file."""
        if not self.player:
            log.error("MPV player not initialized")
            return
        if not os.path.exists(path):
            raise FileNotFoundError(f"The file {path} does not exist.")
        try:
            self.player.stop()
            self.player.pause = False
            self.player.play(path)
        except Exception as e:
            log.error(f"Failed to play sound: {e}")

    @property
    def is_playing(self) -> bool:
        """Whether Stewart's own mpv player is actively playing (never triggers lazy init)."""
        if self._player is None:
            return False
        try:
            return not getattr(self._player, "idle_active", True) and not bool(getattr(self._player, "pause", False))
        except Exception:
            return False

    @property
    def is_paused(self) -> bool:
        """Whether Stewart's own mpv player has loaded media currently paused (never triggers lazy init)."""
        if self._player is None:
            return False
        try:
            return not getattr(self._player, "idle_active", True) and bool(getattr(self._player, "pause", False))
        except Exception:
            return False

    def stop(self):
        if self.player:
            self.player.stop()

    def pause(self):
        if self.player:
            self.player.pause = True

    def resume(self):
        if self.player:
            self.player.pause = False
