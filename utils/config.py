from pathlib import Path

from utils.constants import DEFAULT_CONFIG_DIR, USER_CONFIG_DIR
from utils.system import load_yaml


def _merge(base: dict, override: dict) -> dict:
    merged = base.copy()
    for k, v in override.items():
        if k in merged and isinstance(merged[k], dict) and isinstance(v, dict):
            merged[k] = _merge(merged[k], v)
        else:
            merged[k] = v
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


def load_config(lang: str, user: bool = True) -> dict:
    """
    Builds the effective config: bundled config.yaml, overridden by ~/.stewart/config.yaml
    and $STEWART_CONFIG_DIR/config.yaml, then overlaid with the language file for `lang`. Without `user`,
    the user's config.yaml is left out.
    """
    base_path = DEFAULT_CONFIG_DIR / "config.yaml"
    config = load_yaml(str(base_path)) or {}

    for override in (Path.home() / ".stewart" / "config.yaml", USER_CONFIG_DIR / "config.yaml"):
        if user and override.exists() and override != base_path:
            config = _merge(config, load_yaml(str(override)) or {})

    for lang_path in (USER_CONFIG_DIR / f"langs/{lang}.yaml", DEFAULT_CONFIG_DIR / f"langs/{lang}.yaml",
                      DEFAULT_CONFIG_DIR / "langs/en.yaml"):
        if lang_path.exists():
            return _apply_language(config, load_yaml(str(lang_path)) or {}, lang)
    return config
