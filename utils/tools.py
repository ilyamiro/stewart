"""
The plugins' tools, for the agent and the user: `stewart --<tool> ARGUMENTS` runs run(ARGUMENTS) of the module of a
plugin that its manifest names for it (`tools: {<tool>: <module>}`), without starting the assistant. run() returns
what is printed: text, or anything else as JSON; a ValueError or OSError is the error said instead.
"""
import importlib
import json
import sys
from pathlib import Path
from types import ModuleType

from utils.constants import DEFAULT_PLUGINS_DIR, USER_PLUGINS_DIR
from utils.system import load_yaml


def _manifests():
    for base in dict.fromkeys((DEFAULT_PLUGINS_DIR, USER_PLUGINS_DIR)):
        for manifest in sorted(Path(base).glob("*/manifest.yaml")):
            yield manifest.parent, load_yaml(str(manifest)) or {}


def names() -> dict:
    """Each tool, with the name of its plugin."""
    return {tool: manifest.get("name") or directory.name
            for directory, manifest in _manifests() for tool in manifest.get("tools") or {}}


def load(tool: str) -> ModuleType:
    """The module of `tool`; LookupError if no plugin has it."""
    for directory, manifest in _manifests():
        module = (manifest.get("tools") or {}).get(tool)
        if module:
            package = f"plugins.{manifest.get('name') or directory.name}"
            if package not in sys.modules:  # as api/plugins.py makes it, so that its modules import each other
                sys.modules[package] = ModuleType(package)
                sys.modules[package].__path__ = [str(directory)]
            return importlib.import_module(f"{package}.{module}")
    raise LookupError(f"unknown option --{tool}, see stewart --help")


def run(tool: str, arguments: list):
    """Runs `tool` with `arguments` and exits."""
    try:
        module = load(tool)
    except LookupError as e:
        sys.exit(f"stewart: {e}")
    try:
        result = module.run(arguments)
    except (ValueError, OSError) as e:
        sys.exit(f"stewart: {e}")
    print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False))
    sys.exit(0)
