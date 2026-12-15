import hashlib
import os
import tomllib
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

APP_NAME = "stewart"
PROJECT_DIR = Path(__file__).resolve().parent.parent


def _read_version() -> str:
    """Version from pyproject.toml when running from source, else from the installed package metadata."""
    pyproject = PROJECT_DIR / "pyproject.toml"
    if pyproject.exists():
        with open(pyproject, "rb") as f:
            return tomllib.load(f)["project"]["version"]
    from importlib import metadata

    try:
        return metadata.version(APP_NAME)
    except metadata.PackageNotFoundError:
        return "unknown"


APP_VERSION = _read_version()


def _read_build() -> str:
    """
    Which code runs, so that a session can be compared with the repository: the version, the commit and, when built by
    default.nix (which sets STEWART_BUILD), the start of the source's store hash, else whether there were uncommitted
    changes.
    """
    built = os.environ.get("STEWART_BUILD")
    if built:
        commit, source = built.split()
        return f"{APP_VERSION}, commit {commit[:7]}, source {source}"
    import subprocess
    try:
        git = ["git", "-C", str(PROJECT_DIR)]
        commit = subprocess.run([*git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip()
        changed = subprocess.run([*git, "status", "--porcelain"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return APP_VERSION
    if not commit:
        return APP_VERSION
    return f"{APP_VERSION}, commit {commit}" + (" with uncommitted changes" if changed else "")


BUILD = _read_build()

APP_ID = hashlib.sha256(f"{APP_NAME}:{APP_VERSION}".encode()).hexdigest()[:16]
CACHING_MARKER_FILENAME = ".stewart_cache_info.json"

# XDG Base Directory specification
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
XDG_CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
XDG_STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))

# User-specific mutable directories
USER_CONFIG_DIR = Path(os.environ.get("STEWART_CONFIG_DIR", XDG_CONFIG_HOME / APP_NAME))
USER_CACHE_DIR = Path(os.environ.get("STEWART_CACHE_DIR", XDG_CACHE_HOME / APP_NAME))
USER_DATA_DIR = Path(os.environ.get("STEWART_DATA_DIR", XDG_DATA_HOME / APP_NAME))
USER_STATE_DIR = Path(os.environ.get("STEWART_STATE_DIR", XDG_STATE_HOME / APP_NAME))

# Bundled fallback directories
DEFAULT_CONFIG_DIR = PROJECT_DIR / "config"
DEFAULT_DATA_DIR = PROJECT_DIR / "data"
DEFAULT_PLUGINS_DIR = PROJECT_DIR / "plugins"

def get_lang_file() -> Path:
    user_file = USER_CONFIG_DIR / "lang.txt"
    if user_file.exists():
        return user_file
    local_file = Path.cwd() / "config" / "lang.txt"
    if local_file.exists():
        return local_file
    return DEFAULT_CONFIG_DIR / "lang.txt"

def get_config_file() -> Path:
    dot_stewart = Path.home() / ".stewart" / "config.yaml"
    if dot_stewart.exists():
        return dot_stewart
    if (USER_CONFIG_DIR / "config.yaml").exists():
        return USER_CONFIG_DIR / "config.yaml"
    return DEFAULT_CONFIG_DIR / "config.yaml"

# Effective configuration paths
CONFIG_FILE = get_config_file()

# Plugins
USER_PLUGINS_DIR = USER_DATA_DIR / "plugins"

# Logs & Cache
LOG_DIR = str(USER_STATE_DIR / "logs")
TTS_CACHE_DIR = USER_CACHE_DIR / "tts"
LOG_FILENAME = os.path.join(LOG_DIR, f"log_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log")

# Assets
SOUNDS_DIR = DEFAULT_DATA_DIR / "sounds"
BEEP_SOUND = SOUNDS_DIR / "beep.wav"
