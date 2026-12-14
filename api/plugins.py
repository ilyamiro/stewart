"""
Plugin loading.

A plugin is a directory containing:
  manifest.yaml          `name: <plugin name>`; optionally `enabled: false` for a plugin the user has to turn on
                         and `settings:`, the defaults of its settings. Both are overridden by
                         `plugins.<plugin name>` of the user's config.yaml.
  *.py                   modules that register actions with `@app.action`, loaded in alphabetical order; they can
                         import each other (`from .other import x`)
  commands.yaml          optional; the voice commands' language-independent data, by command id
  locales/<lang>.yaml    optional; `strings:` for app.locales.translate() and
                         `commands:` (each command id's phrases, synonyms and responses)
"""
import importlib.util
import logging
import sys
from pathlib import Path
from types import ModuleType

from utils.system import load_yaml

log = logging.getLogger("API: plugins")


def _import_module(plugin_name: str, path: Path):
    module_name = f"plugins.{plugin_name}.{path.stem}"
    if module_name in sys.modules:  # already imported by another module of the plugin
        return
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        sys.modules.pop(module_name, None)
        log.error(f"Failed to load plugin module {path}: {e}", exc_info=True)


def load_plugin(app, directory: Path):
    manifest = load_yaml(str(directory / "manifest.yaml")) or {}
    name = manifest.get("name") or directory.name

    settings = {"enabled": manifest.get("enabled", True), **(manifest.get("settings") or {}),
                **(app.config.setdefault("plugins", {}).get(name) or {})}
    app.config["plugins"][name] = settings
    if not settings["enabled"]:
        log.info(f"Plugin '{name}' is not enabled")
        return

    locale_path = directory / "locales" / f"{app.lang}.yaml"
    locale = (load_yaml(str(locale_path)) if locale_path.exists() else None) or {}
    app.locales.add(name, locale.get("strings") or {})

    package = ModuleType(f"plugins.{name}")
    package.__path__ = [str(directory)]
    sys.modules[package.__name__] = package
    for module_path in sorted(directory.glob("*.py")):
        _import_module(name, module_path)

    commands_path = directory / "commands.yaml"
    shared = load_yaml(str(commands_path)) if commands_path.exists() else None
    app.add_commands(name, shared, locale.get("commands"))
    log.info(f"Loaded plugin '{name}' from {directory}")


def load_plugins(app, *plugin_dirs: Path):
    for base in plugin_dirs:
        if not base.is_dir():
            continue
        for directory in sorted(base.iterdir()):
            if (directory / "manifest.yaml").is_file():
                load_plugin(app, directory)
