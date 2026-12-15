import logging
import random

log = logging.getLogger("API: locales")


def _flatten(d: dict, prefix: str = "") -> dict:
    items = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            items.update(_flatten(v, key))
        else:
            items[key] = v
    return items


class Locales:
    """Per-plugin translated strings for the active language."""

    def __init__(self):
        self._strings: dict = {}

    def add(self, plugin: str, strings: dict):
        self._strings[plugin] = _flatten(strings)

    def has(self, plugin: str, key: str) -> bool:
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
