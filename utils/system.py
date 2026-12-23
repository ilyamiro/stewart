"""Small helpers of the operating system: YAML files, the socket, notifications, quiet C-level stderr."""
import contextlib
import ctypes
import gc
import logging
import os
import re
import sys
import threading
from pathlib import Path

import yaml

from utils.constants import PROJECT_DIR, USER_STATE_DIR

log = logging.getLogger("utils")

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_STDERR_LOCK = threading.Lock()
_STDERR_DEPTH = 0
_STDERR_SAVED_FD = None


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


def free_memory():
    """Gives the memory of a model just let go of back to the system, which Python and the C library would keep."""
    gc.collect()
    with contextlib.suppress(OSError, AttributeError):  # not on every system
        ctypes.CDLL(None).malloc_trim(0)


def load_yaml(path):
    """Loads a YAML file, returning None (with a warning) when it does not exist."""
    if not os.path.exists(path):
        log.warning(f"File {path} does not exist")
        return None
    with open(path, "r", encoding="utf-8") as file:
        return yaml.load(file, Loader=_YAML_LOADER)


def socket_path() -> Path:
    """The socket a running Stewart serves, see app/server.py."""
    if os.environ.get("STEWART_SOCKET"):
        return Path(os.environ["STEWART_SOCKET"])
    return Path(os.environ.get("XDG_RUNTIME_DIR") or USER_STATE_DIR) / "stewart.sock"


def admin() -> bool:
    """Whether Stewart runs as root."""
    return os.geteuid() == 0


def notify(title: str, message: str, timeout: int = 10):
    """A desktop notification, with Stewart's icon; a failure is only logged."""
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
    """`filename` with the characters that file systems refuse replaced by underscores."""
    return re.sub(r'[<>:"/\\|?*]', '_', filename).strip()
