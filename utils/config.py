"""Builds the effective config: config.yaml, the user's overrides and the language file."""
import logging
import os
import sys

from utils.constants import DEFAULT_CONFIG_DIR, USER_CONFIG_DIR
from utils.system import load_yaml

log = logging.getLogger("config")

LANGUAGE_ALIASES = {
    "ru": "ru", "rus": "ru", "russian": "ru", "русский": "ru",
    "en": "en", "eng": "en", "english": "en", "en_us": "en", "en_gb": "en",
}


def _merge(base: dict, override: dict) -> dict:
    """`base` with `override` laid over it, nested dicts merged key by key."""
    merged = base.copy()
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _apply_language(config: dict, lang_config: dict, lang: str) -> dict:
    """
    Overlays the language file (`specifications`, `answers`, `commands`) onto the base config. The user's config.yaml
    changes its specifications under `specifications.<lang>`.
    """
    merged = config.copy()
    specs = _merge(lang_config.get("specifications", {}), (config.get("specifications") or {}).get(lang) or {})
    merged["specifications"] = {lang: specs}

    if "audio" in merged and specs.get("audio"):
        merged["audio"].setdefault("stt", {}).update(specs["audio"].get("stt", {}))
    if "settings" in merged:
        if specs.get("triggers"):
            merged["settings"].setdefault("trigger", {})["triggers"] = specs["triggers"]
        if specs.get("user"):
            merged["settings"]["user"] = specs["user"]
    if "start-up" in merged and specs.get("start-up"):
        merged["start-up"].update(specs["start-up"])
    for key in ("answers", "commands"):
        if key in lang_config:
            merged[key] = lang_config[key]
    return merged


def _load_base(user: bool = True) -> dict:
    """The bundled config.yaml, overridden by the user's (USER_CONFIG_DIR/config.yaml) unless `user` is False."""
    base_path = DEFAULT_CONFIG_DIR / "config.yaml"
    config = load_yaml(str(base_path)) or {}
    override = USER_CONFIG_DIR / "config.yaml"
    if user and override.exists() and override != base_path:
        config = _merge(config, load_yaml(str(override)) or {})
    return config


def load_config(lang: str, user: bool = True) -> dict:
    """
    Builds the effective config: the bundled config.yaml, overridden by the user's, then overlaid with the language
    file for `lang`. Without `user`, the user's config.yaml is left out.
    """
    config = _load_base(user)
    for lang_path in (USER_CONFIG_DIR / f"langs/{lang}.yaml", DEFAULT_CONFIG_DIR / f"langs/{lang}.yaml",
                      DEFAULT_CONFIG_DIR / "langs/en.yaml"):
        if lang_path.exists():
            return _apply_language(config, load_yaml(str(lang_path)) or {}, lang)
    return config


def normalize_lang(lang: str) -> str:
    """Normalizes a language name or code to a 2-letter code (e.g. 'russian' -> 'ru')."""
    if not lang:
        return "en"
    clean = lang.strip().lower()
    return LANGUAGE_ALIASES.get(clean, clean)


def _move_lang_txt():
    """Moves the language kept in USER_CONFIG_DIR/lang.txt until December 2026, which came first, into config.yaml."""
    old = USER_CONFIG_DIR / "lang.txt"
    if not old.exists():
        return
    from utils import settings  # which reads this module, and the language: lang.txt must be gone by then
    value = old.read_text(encoding="utf-8").strip()
    old.unlink()
    try:
        if value:
            settings.set_lang(value)
    except (ValueError, OSError) as e:
        old.write_text(f"{value}\n", encoding="utf-8")
        log.error(f"The language of {old} could not be moved into config.yaml: {e}")


def load_lang() -> str:
    """The language: $STEWART_LANG, then --lang/-l, then `lang.prefix` of config.yaml, else 'en'."""
    lang_from_env = os.environ.get("STEWART_LANG")
    if lang_from_env:
        return normalize_lang(lang_from_env)

    for position, arg in enumerate(sys.argv):
        if arg in ("--lang", "-l") and position + 1 < len(sys.argv):
            return normalize_lang(sys.argv[position + 1])
        if arg.startswith("--lang="):
            return normalize_lang(arg.split("=", 1)[1])

    _move_lang_txt()
    prefix = (_load_base().get("lang") or {}).get("prefix")
    return normalize_lang(prefix) if prefix else "en"
