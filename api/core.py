"""AppAPI: the object plugins reach as `from api import app`, which holds the shared services and registries."""
import functools
import logging
import os
import random
import re
import sys
import threading
from typing import Callable

from utils import settings
from utils.config import load_config, load_lang
from utils.constants import DEFAULT_PLUGINS_DIR, USER_CONFIG_DIR, USER_PLUGINS_DIR
from utils.lang import lang_helpers
from utils.system import load_yaml

from .commands import Command, Manager
from .conversations import Conversations
from .events import Event, EventLogger
from .locales import Locales
from .plugins import load_plugins
from .runtime import Runtime
from .services.audio import AudioService
from .services.desktop import DesktopService
from .shown import Failure, Result
from .speech import Speech

log = logging.getLogger("API: app")


def _extend(base: dict, extra: dict) -> dict:
    """`base` with `extra` merged in: dicts merge, lists are extended, other values are replaced."""
    merged = dict(base)
    for key, value in extra.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = _extend(merged[key], value)
        elif isinstance(merged.get(key), list) and isinstance(value, list):
            merged[key] = merged[key] + [item for item in value if item not in merged[key]]
        else:
            merged[key] = value
    return merged


class AppAPI:
    """
    Shared services of the assistant. Plugins reach it as `from api import app`.

    Plugin-facing surface:
      app.action           decorator registering a function as a voice-command action
      app.on_start         decorator registering a function to call once every plugin and command is loaded
      app.request_handler  decorator registering a function offered each request before its commands run
      app.agent_notes      decorator registering a function that tells the agent what helps with a request
      app.agent_knows      decorator registering a function that tells the agent what it always needs to know
      app.Result           what an action returns: what Stewart answers and what the desktop app shows of it
      app.Failure          raised by an action that failed, with what Stewart says of it
      app.say / say_sync   speak text, other than an action's answer: when a timer rings, what the agent answers
      app.play_sound       play a short sound file, without listening to it
      app.lang, app.config, app.lang_utils (number/time helpers for the active language)
      app.locales          per-plugin strings (app.locales.translate(plugin, key, **kwargs))
      app.asleep           whether Stewart only listens for the wake word; a "status" event tells of each change
      app.desktop, app.audio, app.runtime, app.manager, app.Command, app.events
      app.conversations    the conversations shown by the desktop app
      app.change_setting   stores a setting that is `live` and applies it, as the desktop app does
      app.trace            records in the session why the request being handled went where it did
      app.add_commands     add commands from commands.yaml data + phrases of the active language
    """

    def __init__(self):
        self.lang = load_lang()
        self.config = load_config(self.lang)
        self.asleep = self._starts_asleep()  # whether it only listens for the wake word: what is heavy is not loaded
        self.lang_utils = lang_helpers(self.lang)

        self.runtime = Runtime()
        self.manager = Manager(self.lang_utils.stem, lang=self.lang)
        self.Command = Command
        self.Event = Event
        self.Result = Result
        self.Failure = Failure
        self.events = EventLogger()
        self.conversations = Conversations(self.events, self.runtime)
        self.locales = Locales()
        self.desktop = DesktopService()
        self.audio = AudioService()
        self.speech = Speech(self.config, self.lang, self.runtime, self.events, self.conversations,
                             resting=self.asleep)

        self.actions: dict[str, Callable] = {}
        self.start_hooks: list[Callable] = []
        self.request_handlers: list[Callable] = []
        self.note_sources: list[Callable] = []
        self.knowledge_sources: list[Callable] = []
        self._handling = threading.local()  # the message of the request being handled on this thread
        user_commands = USER_CONFIG_DIR / "commands" / f"{self.lang}.yaml"
        self.user_commands = (load_yaml(str(user_commands)) if user_commands.exists() else None) or {}

    def _starts_asleep(self) -> bool:
        """`start-up.asleep`, but not without a microphone, nor when it was awake before it was restarted."""
        return (self.config["start-up"]["asleep"] and not self.config["settings"]["text-mode"]
                and "--text-mode" not in sys.argv and "STEWART_AWAKE" not in os.environ)

    def sleep(self):
        """Lets go of what is only needed awake; plugins are told by the "status" event, whose `mic` is "asleep"."""
        self.asleep = True
        self.speech.rest()
        self.events.publish("status", mic="asleep")

    def wake(self):
        """The opposite of sleep(); once it listens, `mic` is "listening"."""
        self.asleep = False
        self.speech.wake()

    def action(self, func: Callable = None, *, accepts: Callable = None) -> Callable:
        """
        Registers `func` as the action named after it, as `<plugin>.<name>`: the commands of its plugin run it.
        Optional `accepts(context, lang)` gates `understood()`.
        """
        def register(action: Callable) -> Callable:
            module = action.__module__.split(".")
            name = f"{module[1] if module[0] == 'plugins' and len(module) > 2 else 'core'}.{action.__name__}"
            if name in self.actions:
                log.error(f"The action {name} is registered twice: the latter is kept")
            self.actions[name] = action
            if accepts is not None:
                self.manager.validators[name] = accepts
            return action
        return register(func) if func is not None else register

    def find_action(self, name: str):
        """The action `<plugin>.<name>`, or for a name alone the one action of that name; None if there is none."""
        if name in self.actions:
            return self.actions[name]
        found = [action for key, action in self.actions.items() if key.rpartition(".")[2] == name]
        if len(found) > 1:
            log.error(f"There are {len(found)} actions named {name}: say which plugin's")
        return found[0] if len(found) == 1 else None

    def on_start(self, func: Callable) -> Callable:
        """Registers `func` to be called without arguments once every plugin and command is loaded."""
        self.start_hooks.append(func)
        return func

    def request_handler(self, func: Callable) -> Callable:
        """
        Registers `func` to be offered each request before the voice commands found in it run. It is called as
        func(request, commands=, understood=, addressed=, typed=) and returns True to take the request over, in which
        case none of `commands` run:
          request     what was said, without the wake word and without commands already run early
          commands    the voice commands found in it
          understood  whether those commands account for everything that was said; the request is not offered
                      when they do and one of them is `taken_over: false` (stop, sleep)
          addressed   whether the user was certainly talking to the assistant (False: no wake word is required
                      and none was said)
          typed       whether the request was written in the desktop app; it is then passed exactly as written
        It is called on the listening thread, so it must return at once. With a handler registered, Vosk always
        starts in free speech mode: the restricted grammar turns every other word into a command's.
        """
        self.request_handlers.append(func)
        return func

    def agent_notes(self, func: Callable = None, *, about: tuple = (), whole: tuple = ()) -> Callable:
        """
        Registers `func` to be called with each request an agent is about to get (see plugins/antigravity). It returns
        what helps with that request, such as the commands to use, or "". It may take its time: the agent waits.
        With `about` (beginnings of words) or `whole` (words), it is called only for the requests with such a word, and
        "" is the notes of the others.
        """
        def register(source: Callable) -> Callable:
            if about or whole:
                topic = source

                @functools.wraps(topic)
                def source(request):
                    words = re.findall(r"\w+", request.lower())
                    return topic(request) if any(word.startswith(tuple(about)) or word in whole for word in words) else ""
            self.note_sources.append(source)
            return source
        return register(func) if func is not None else register

    def agent_knows(self, func: Callable) -> Callable:
        """
        Registers `func` to be called without arguments when an agent is set up (see plugins/antigravity), once every
        plugin and command is loaded. It returns what the agent always needs to know, such as the programs the voice
        commands start, or "". It goes into the agent's instructions.
        """
        self.knowledge_sources.append(func)
        return func

    def handling(self, message):
        """Makes `message` (a user message of app.conversations) the request that trace() records in."""
        self._handling.message = message

    def trace(self, **fields):
        """
        Records `fields` in the trace of the request being handled on this thread, as a request handler does when it
        takes one over: route="agent", why="...". Returns the request's message, for conversations.trace() later.
        """
        message = getattr(self._handling, "message", None)
        if message is not None:
            self.conversations.trace(message, **fields)
        return message

    def change_setting(self, key: str, value):
        """Stores `value` as the user's setting `key`, one that is `live`, and applies it; ValueError if it cannot have it."""
        settings.change(key, value)
        settings.set_value(self.config, key, value)
        self.events.publish("setting", key=key, value=value)

    def add_commands(self, source: str, shared: dict, local: dict):
        """
        Adds the commands of `source` (a plugin name, or `core`): commands.yaml data and the phrases of the
        active language, extended by `source` in ~/.config/stewart/commands/<lang>.yaml.
        """
        local = _extend(local or {}, self.user_commands.get(source) or {})
        self.manager.add_from_config(shared, local, source)

    def load_plugins(self):
        """Loads the bundled plugins, then the user's."""
        plugin_dirs = [DEFAULT_PLUGINS_DIR]
        if USER_PLUGINS_DIR != DEFAULT_PLUGINS_DIR:
            plugin_dirs.append(USER_PLUGINS_DIR)
        load_plugins(self, *plugin_dirs)

    @property
    def is_speaking(self) -> bool:
        return self.speech.is_speaking

    @is_speaking.setter
    def is_speaking(self, value: bool):
        self.speech.is_speaking = value

    @property
    def deaf(self) -> bool:
        return self.speech.deaf

    def say(self, text: str, no_audio=False, prosody=94, speaker=None, cache=True, ended=None, **fields):
        self.speech.say(text, no_audio=no_audio, prosody=prosody, speaker=speaker, cache=cache, ended=ended, **fields)

    def say_sync(self, text: str, no_audio=False, prosody=94, speaker=None, cache=True, **fields):
        self.speech.say_sync(text, no_audio=no_audio, prosody=prosody, speaker=speaker, cache=cache, **fields)

    def play_sound(self, path: str):
        self.speech.play_sound(path)

    def acknowledge(self):
        """Answers being called without a recognised command ("Yes, sir?")."""
        answer = random.choice(self.config["answers"]["default"])
        self.say(answer)
