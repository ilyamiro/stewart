"""
The settings as the desktop app shows and changes them. They stay in the user's YAML files, whose comments and order
are kept:
  config.yaml            most of them, by the path in their key: `audio.tts.speed`
  commands/<lang>.yaml   what is added to a voice command: `commands.<plugin>.<command>.<phrases/synonyms/responses>`
  lang.txt               the language

config/settings.yaml describes the assistant's own settings and each plugin's manifest.yaml those of the plugin.
A description has a `title` and may have:
  description, unit
  default     for a setting that is not in config/config.yaml
  options     the values to choose from: a list, or value -> title
  custom      whether other values than the options can be entered
  options-from  the status value (see app/server.py) with the options a running Stewart knows
  min, max, step
  when        other settings -> the value(s) with which this one has an effect
  languages   those the setting exists in
  live        whether a change takes effect at once, without restarting Stewart
The type follows from the default value.

`stewart --settings` serves this to the app while Stewart is not running (see serve()).
"""
import io
import json
import os
import sys
from pathlib import Path

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from utils.config import load_config
from utils.constants import DEFAULT_CONFIG_DIR, DEFAULT_PLUGINS_DIR, USER_CONFIG_DIR, USER_PLUGINS_DIR
from utils.system import load_lang, load_yaml, set_lang

LANGUAGE = "lang.prefix"
LANGUAGE_NAMES = {"en": "english", "ru": "russian"}
COMMAND_PARTS = ("phrases", "synonyms", "responses")


def _get(config: dict, key: str):
    for part in key.split("."):
        config = config.get(part) if isinstance(config, dict) else None
    return config


def _plugins() -> dict:
    """The manifests of the installed plugins by name, each with its `directory`."""
    found = {}
    for base in (DEFAULT_PLUGINS_DIR, USER_PLUGINS_DIR):
        for path in sorted(base.glob("*/manifest.yaml")):
            manifest = load_yaml(str(path)) or {}
            found[manifest.get("name") or path.parent.name] = {**manifest, "directory": path.parent}
    return found


def load_settings(lang: str, plugins: dict = None, user: bool = True) -> dict:
    """The configuration in `lang` with the plugins' settings; without `user`, as it is by default."""
    config = load_config(lang, user)
    chosen = config.setdefault("plugins", {})
    for name, manifest in (_plugins() if plugins is None else plugins).items():
        chosen[name] = {"enabled": manifest.get("enabled", True), **(manifest.get("settings") or {}),
                        **(chosen.get(name) or {})}
    return config


def set_value(config: dict, key: str, value):
    *parts, last = key.split(".")
    for part in parts:
        config = config.setdefault(part, {})
    config[last] = value


def _field(key: str, about: dict, default) -> dict:
    options = about.get("options") or []
    if not isinstance(options, dict):
        options = {value: str(value) for value in options}
    if isinstance(default, bool):
        kind = "switch"
    elif options or "options-from" in about:
        kind = "choice"
    elif isinstance(default, (int, float)):
        kind = "number"
    elif isinstance(default, list):
        kind = "list"
    else:
        kind = "text"
    field = {"key": key, "type": kind, "default": default if default is not None else "", "title": about.get("title") or key.rpartition(".")[2].replace("-", " ").capitalize(),
             "description": about.get("description", ""), "live": about.get("live", False),
             "options": [{"value": value, "title": title} for value, title in options.items()],
             "custom": about.get("custom", False), "optionsFrom": about.get("options-from", ""),
             "when": [{"key": other, "values": values if isinstance(values, list) else [values]}
                      for other, values in (about.get("when") or {}).items()]}
    if kind == "number":
        whole = isinstance(default, int)
        field |= {"whole": whole, "min": about.get("min", 0), "max": about.get("max", 1000000),
                  "step": about.get("step", 1 if whole else 0.1), "unit": about.get("unit", "")}
    return field


def _fields(abouts: dict, prefix: str, lang: str, defaults: dict) -> list:
    fields = []
    for key, about in abouts.items():
        about = about or {}
        if lang in about.get("languages", [lang]):
            key = prefix + key.replace("{lang}", lang)
            default = _get(defaults, key)
            fields.append(_field(key, about, about.get("default") if default is None else default))
    return fields


def _as_list(value) -> list:
    return [value] if isinstance(value, str) else list(value or [])


def _synonyms(synonyms: dict) -> list:
    """`{"open": ["launch", "start"]}` as the lines the app shows: "open: launch, start"."""
    return [f"{word}: {', '.join(map(str, _as_list(same)))}" for word, same in (synonyms or {}).items()]


def _commands(lang: str, plugins: dict) -> list:
    own = load_yaml(str(path)) if (path := _commands_path(lang)).exists() else {}
    local = load_config(lang).get("commands") or {}
    sources = [("core", "Stewart", load_yaml(str(DEFAULT_CONFIG_DIR / "commands.yaml")) or {}, local)]
    for name, manifest in plugins.items():
        shared, local = manifest["directory"] / "commands.yaml", manifest["directory"] / f"locales/{lang}.yaml"
        sources.append((name, manifest.get("title") or name, (load_yaml(str(shared)) if shared.exists() else None) or {},
                        ((load_yaml(str(local)) if local.exists() else None) or {}).get("commands") or {}))
    commands = []
    for source, title, shared, local in sources:
        added = (own or {}).get(source) or {}
        for command in [*local, *(added.keys() - local.keys())]:
            said, more = local.get(command) or {}, added.get(command) or {}
            if not (shared.get(command, {}).get("action") or said.get("action") or more.get("action")):
                continue  # as in Manager.add_from_config()
            links = {**(said.get("links") or {}), **(more.get("links") or {})}
            commands.append({
                "key": f"commands.{source}.{command}", "plugin": source, "pluginTitle": title,
                "phrases": _as_list(said.get("phrases")), "synonyms": _synonyms(said.get("synonyms")),
                "responses": _as_list(said.get("responses")),
                "links": [", ".join(map(str, _as_list(phrases))) for phrases in links.values()],
                "own": {"phrases": _as_list(more.get("phrases")), "synonyms": _synonyms(more.get("synonyms")),
                        "responses": _as_list(more.get("responses"))}})
    return commands


def describe() -> dict:
    """Everything the app shows: the pages of settings, the plugins and the commands, with the values in use."""
    lang = load_lang()
    plugins = _plugins()
    defaults, chosen = load_settings(lang, plugins, user=False), load_settings(lang, plugins)
    pages = []
    for page in load_yaml(str(DEFAULT_CONFIG_DIR / "settings.yaml")):
        groups = [{"title": group.get("title", ""), "fields": _fields(group["fields"], "", lang, defaults)}
                  for group in page["groups"]]
        pages.append({**page, "groups": groups})
    described = []
    for name, manifest in plugins.items():
        abouts = {**dict.fromkeys(manifest.get("settings") or {}), **(manifest.get("fields") or {})}
        described.append({"id": name, "title": manifest.get("title") or name.capitalize(),
                          "description": manifest.get("description", ""), "enabled": f"plugins.{name}.enabled",
                          "fields": _fields(abouts, f"plugins.{name}.", lang, defaults)})
    commands = _commands(lang, plugins)

    values, default_values = {LANGUAGE: lang}, {}
    for field in _all_fields(pages, described):
        key = field["key"]
        if key != LANGUAGE:
            value, default_values[key] = _get(chosen, key), field["default"]
            values[key] = field["default"] if value is None else value
    for plugin in described:
        values[plugin["enabled"]] = _get(chosen, plugin["enabled"])
    for command in commands:
        own = command.pop("own")
        values |= {f"{command['key']}.{part}": own[part] for part in COMMAND_PARTS}
    return {"pages": pages, "plugins": described, "commands": commands, "values": values, "defaults": default_values}


def _all_fields(pages: list, plugins: list):
    for page in pages:
        for group in page["groups"]:
            yield from group["fields"]
    for plugin in plugins:
        yield from plugin["fields"]


def live_keys(described: dict) -> set:
    """The settings whose changes need no restart."""
    return {field["key"] for field in _all_fields(described["pages"], described["plugins"]) if field["live"]}


def _checked(field: dict, value):
    """`value` as it is stored, or ValueError if the setting cannot have it."""
    kind, title = field["type"], field["title"]
    if kind == "switch" and isinstance(value, bool):
        return value
    if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
        if not field["min"] <= value <= field["max"]:
            raise ValueError(f"{title} must be between {field['min']} and {field['max']}")
        return round(value) if field["whole"] else round(float(value), 6)
    if kind == "list" and isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(dict.fromkeys(item.strip() for item in value if item.strip()))
    if kind == "choice":
        for option in field["options"]:
            if option["value"] == value:
                return option["value"]
        if (field["custom"] or field["optionsFrom"]) and isinstance(value, str) and value.strip():
            return value.strip()
    if kind == "text" and isinstance(value, str):
        return value.strip()
    raise ValueError(f"{title} cannot be {value!r}")


def _checked_addition(part: str, value):
    """The phrases, synonyms or responses added to a command, as they are stored."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"Not a list: {value!r}")
    value = [" ".join(item.split()) for item in value if item.strip()]
    if part == "responses":
        return list(dict.fromkeys(value))
    if part == "phrases":
        return list(dict.fromkeys(phrase.lower() for phrase in value))
    synonyms = {}
    for line in value:
        word, _, same = line.lower().partition(":")
        same = [w.strip() for w in same.split(",") if w.strip()]
        if not word.strip() or not same:
            raise ValueError("Write synonyms as “word: synonym, synonym”")
        synonyms.setdefault(word.strip(), []).extend(same)
    return synonyms


def change(key: str, value):
    """Stores `value` in the user's files as the setting `key` of describe(); ValueError if it cannot have it."""
    described = describe()
    if key.startswith("commands."):
        command, _, part = key.rpartition(".")
        if part not in COMMAND_PARTS or all(known["key"] != command for known in described["commands"]):
            raise ValueError(f"Unknown setting {key}")
        _store(_commands_path(load_lang()), key.split(".")[1:], _checked_addition(part, value))
        return
    if any(plugin["enabled"] == key for plugin in described["plugins"]):
        field = {"type": "switch", "title": "enabled"}
    else:
        field = next((f for f in _all_fields(described["pages"], described["plugins"]) if f["key"] == key), None)
        if field is None:
            raise ValueError(f"Unknown setting {key}")
    value = _checked(field, value)
    _store(USER_CONFIG_DIR / "config.yaml", key.split("."), value)
    if key == LANGUAGE:
        _store(USER_CONFIG_DIR / "config.yaml", ["lang", "name"], LANGUAGE_NAMES.get(value, value))
        set_lang(value)  # lang.txt comes before config.yaml


def _commands_path(lang: str) -> Path:
    return USER_CONFIG_DIR / "commands" / f"{lang}.yaml"


def _quoted(value):
    """`value` with the strings quoted that YAML 1.1, as Stewart reads it, would take for something else ("on", "1")."""
    if isinstance(value, dict):
        return {_quoted(k): _quoted(v) for k, v in value.items()}
    if isinstance(value, list):
        items = CommentedSeq(_quoted(item) for item in value)
        items.fa.set_flow_style()  # [on, one, line]
        return items
    if isinstance(value, str):
        try:
            same = yaml.safe_load(value) == value
        except yaml.YAMLError:
            same = False
        return value if same else DoubleQuotedScalarString(value)
    return value


def _store(path: Path, keys: list, value):
    """Sets `value` in a YAML file, leaving the rest of it as it is."""
    editor = YAML()
    editor.preserve_quotes = True
    editor.width = 1000000
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    document = editor.load(text)
    kept = text if document is None else ""  # nothing but comments
    document = {} if document is None else document
    node = document
    for key in keys[:-1]:
        if not isinstance(node.get(key), dict):
            node[_quoted(key)] = {}
        node = node[key]
    node[_quoted(keys[-1])] = _quoted(value)
    output = io.StringIO()
    editor.dump(document, output)
    path = path.resolve()  # a link stays one
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.new")
    temporary.write_text(kept + output.getvalue(), encoding="utf-8")
    if path.exists():
        temporary.chmod(path.stat().st_mode & 0o777)
    os.replace(temporary, path)


def respond(message: dict) -> dict:
    """Does what the app asked for ({"type": "settings"} or {"type": "set", "key", "value"}) and returns the settings."""
    error = ""
    try:
        if message["type"] == "set":
            change(message["key"], message["value"])
    except (ValueError, OSError, YAMLError, yaml.YAMLError) as e:
        error = str(e)
    try:
        return {**describe(), "error": error}
    except (OSError, yaml.YAMLError) as e:
        return {"error": f"The configuration cannot be read: {e}"}


def serve():
    """Answers the app's messages from the standard input, one JSON object per line, until it is closed."""
    for line in sys.stdin:
        print(json.dumps({"type": "settings", **respond(json.loads(line))}, ensure_ascii=False), flush=True)
