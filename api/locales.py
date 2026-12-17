"""The strings of each plugin, in the language in use."""
import logging
import random

log = logging.getLogger("API: locales")


def _flatten(nested: dict, prefix: str = "") -> dict:
    """`{"a": {"b": 1}}` as `{"a.b": 1}`."""
    flat = {}
    for name, value in nested.items():
        key = f"{prefix}.{name}" if prefix else str(name)
        if isinstance(value, dict):
            flat.update(_flatten(value, key))
        else:
            flat[key] = value
    return flat


class Locales:
    """Per-plugin translated strings for the active language."""

    def __init__(self):
        self._strings: dict = {}

    def add(self, plugin: str, strings: dict):
        """Sets the strings of `plugin`, nested by dots in their keys."""
        self._strings[plugin] = _flatten(strings)

    def has(self, plugin: str, key: str) -> bool:
        """Whether `plugin` has a string `key`."""
        return key in self._strings.get(plugin, {})

    def translate(self, plugin: str, key: str, **kwargs) -> str:
        """Returns the string `key` of `plugin` formatted with kwargs; a list picks a random variant."""
        raw = self._strings.get(plugin, {}).get(key)
        if raw is None:
            log.warning(f"Missing translation: {plugin}.{key}")
            return f"[{plugin}.{key}]"
        if isinstance(raw, list):
            raw = random.choice(raw)
        try:
            return str(raw).format(**kwargs)
        except (KeyError, IndexError):
            return str(raw)
