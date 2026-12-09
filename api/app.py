import logging
import random
from typing import Callable

from utils.constants import DEFAULT_PLUGINS_DIR, USER_PLUGINS_DIR
from utils.lang import lang_helpers
from utils.system import load_lang

from .commands import Command, Manager
from .config import load_config
from .events import Event, EventLogger
from .locales import Locales
from .plugins import load_plugins
from .runtime import Runtime
from .services.audio import AudioService
from .services.desktop import DesktopService
from .speech import Speech

log = logging.getLogger("API: app")


class AppAPI:
    """
    Shared services of the assistant. Plugins reach it as `from api import app`.

    Plugin-facing surface:
      app.action           decorator registering a function as a voice-command action
      app.say / say_sync   speak text
      app.lang, app.config, app.lang_utils (number/time helpers for the active language)
      app.locales          per-plugin strings (app.locales.translate(plugin, key, **kwargs))
      app.desktop, app.audio, app.runtime, app.manager, app.Command, app.events
    """

    def __init__(self):
        self.lang = load_lang()
        self.config = load_config(self.lang)
        self.lang_utils = lang_helpers(self.lang)

        self.runtime = Runtime()
        self.manager = Manager()
        self.Command = Command
        self.Event = Event
        self.events = EventLogger()
        self.locales = Locales()
        self.desktop = DesktopService()
        self.audio = AudioService()
        self.speech = Speech(self.config, self.lang, self.runtime)

        self.actions: dict[str, Callable] = {}

    def action(self, func: Callable) -> Callable:
        """Registers `func` as the action named after it. Actions are called as func(command=, context=, history=)."""
        self.actions[func.__name__] = func
        return func

    def load_plugins(self):
        dirs = [DEFAULT_PLUGINS_DIR]
        if USER_PLUGINS_DIR != DEFAULT_PLUGINS_DIR:
            dirs.append(USER_PLUGINS_DIR)
        load_plugins(self, *dirs)

    @property
    def is_speaking(self) -> bool:
        return self.speech.is_speaking

    @is_speaking.setter
    def is_speaking(self, value: bool):
        self.speech.is_speaking = value

    def say(self, text: str, no_audio=False, prosody=94, speaker=None):
        self.speech.say(text, no_audio=no_audio, prosody=prosody, speaker=speaker)

    def say_sync(self, text: str, no_audio=False, prosody=94, speaker=None):
        self.speech.say_sync(text, no_audio=no_audio, prosody=prosody, speaker=speaker)

    def get_cached_audio_path(self, text: str, prosody=94, speaker=None):
        return self.speech.get_cached_audio_path(text, prosody=prosody, speaker=speaker)

    def acknowledge(self):
        """Answers being called without a recognised command ("Yes, sir?")."""
        answer = random.choice(self.config["answers"]["default"])
        self.say(answer)
        self.events.record(Event("wake_word_used", {"answer": answer}))


app = AppAPI()
