import importlib
from types import ModuleType


def lang_helpers(lang: str) -> ModuleType:
    """Returns the language helper module (number parsing, phrasing) for `lang`, falling back to English."""
    try:
        return importlib.import_module(f"utils.lang.{lang}")
    except ModuleNotFoundError:
        return importlib.import_module("utils.lang.en")
