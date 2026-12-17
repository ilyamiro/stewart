"""Shared helpers of the tests."""
from concurrent.futures import Executor, Future
import sys

from api import app as api
from api.commands import Manager
from app import App
from utils.constants import DEFAULT_PLUGINS_DIR
from utils.lang import lang_helpers
from utils.system import load_yaml

assistant = App(api)
assistant.start()


def plugin(name):
    """A loaded plugin module, e.g. "clock.actions"."""
    return sys.modules[f"plugins.{name}"]


def manager(lang):
    """The bundled plugins' commands in `lang`."""
    result = Manager(lang_helpers(lang).stem, lang=lang, validators=api.manager.validators)
    for directory in DEFAULT_PLUGINS_DIR.iterdir():
        shared = directory / "commands.yaml"
        if shared.exists():
            local = load_yaml(str(directory / f"locales/{lang}.yaml"))["commands"]
            result.add_from_config(load_yaml(str(shared)), local, directory.name)
    return result


class Inline(Executor):
    """An executor that runs what is submitted at once, on the thread that submits it."""

    def submit(self, fn, /, *args, **kwargs):
        future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as e:
            future.set_exception(e)
        return future
