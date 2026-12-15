import contextlib
import logging
import os
import re
import sys
import threading
from pathlib import Path

import yaml

from utils.constants import CONFIG_FILE, PROJECT_DIR, USER_CONFIG_DIR, USER_STATE_DIR, get_lang_file

log = logging.getLogger("utils")

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_STDERR_LOCK = threading.Lock()
_STDERR_DEPTH = 0
_STDERR_SAVED_FD = None

LANGUAGE_ALIASES = {
    "ru": "ru", "rus": "ru", "russian": "ru", "русский": "ru",
    "en": "en", "eng": "en", "english": "en", "en_us": "en", "en_gb": "en",
}


@contextlib.contextmanager
def silence_c_stderr():
    """Silences C-level stderr (file descriptor 2) to eliminate noisy ALSA/Jack/PortAudio logs."""
    global _STDERR_DEPTH, _STDERR_SAVED_FD
    entered = False
    with _STDERR_LOCK:
        try:
            if _STDERR_DEPTH == 0:
                devnull = os.open(os.devnull, os.O_WRONLY)
                old_stderr = os.dup(2)
                sys.stderr.flush()
                os.dup2(devnull, 2)
                os.close(devnull)
                _STDERR_SAVED_FD = old_stderr
            _STDERR_DEPTH += 1
            entered = True
        except Exception:
            entered = False
    if not entered:
        yield
        return
    try:
        yield
    finally:
        with _STDERR_LOCK:
            _STDERR_DEPTH -= 1
            if _STDERR_DEPTH == 0 and _STDERR_SAVED_FD is not None:
                try:
                    sys.stderr.flush()
                    os.dup2(_STDERR_SAVED_FD, 2)
                    os.close(_STDERR_SAVED_FD)
                finally:
                    _STDERR_SAVED_FD = None


def load_yaml(path):
    """Loads a YAML file, returning None (with a warning) when it does not exist."""
    if not os.path.exists(path):
        log.warning(f"File {path} does not exist")
        return None
    with open(path, "r", encoding="utf-8") as file:
        return yaml.load(file, Loader=_YAML_LOADER)


def normalize_lang(lang: str) -> str:
    """Normalizes a language name or code to a 2-letter code (e.g. 'russian' -> 'ru')."""
    if not lang:
        return "en"
    clean = lang.strip().lower()
    return LANGUAGE_ALIASES.get(clean, clean)


def load_lang() -> str:
    """Active language: $STEWART_LANG, then --lang/-l, then lang.txt, then config `lang.prefix`, else 'en'."""
    env_lang = os.environ.get("STEWART_LANG")
    if env_lang:
        return normalize_lang(env_lang)

    for idx, arg in enumerate(sys.argv):
        if arg in ("--lang", "-l") and idx + 1 < len(sys.argv):
            return normalize_lang(sys.argv[idx + 1])
        if arg.startswith("--lang="):
            return normalize_lang(arg.split("=", 1)[1])

    lang_file = get_lang_file()
    if lang_file.exists():
        value = lang_file.read_text(encoding="utf-8").strip()
        if value:
            return normalize_lang(value)

    cfg = load_yaml(CONFIG_FILE) or {}
    prefix = (cfg.get("lang") or {}).get("prefix")
    return normalize_lang(prefix) if prefix else "en"


def set_lang(lang: str) -> str:
    """Permanently sets the active language in USER_CONFIG_DIR/lang.txt; returns the file path."""
    USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    target = USER_CONFIG_DIR / "lang.txt"
    target.write_text(f"{normalize_lang(lang)}\n", encoding="utf-8")
    return str(target)


def socket_path() -> Path:
    """The socket a running Stewart serves, see app/server.py."""
    if os.environ.get("STEWART_SOCKET"):
        return Path(os.environ["STEWART_SOCKET"])
    return Path(os.environ.get("XDG_RUNTIME_DIR") or USER_STATE_DIR) / "stewart.sock"


def admin() -> bool:
    return os.geteuid() == 0


def notify(title: str, message: str, timeout: int = 10):
    try:
        from plyer import notification
        notification.notify(
            app_icon=str(PROJECT_DIR / "data/images/stewart.png"),
            app_name="Stewart",
            title=title,
            message=message,
            timeout=timeout,
        )
    except Exception as e:
        log.warning(f"Could not display notification: {e}")


def sanitize_filename(filename: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', '_', filename).strip()
