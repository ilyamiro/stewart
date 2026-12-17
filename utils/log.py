"""Logging: the file log of a run, quiet third-party libraries, and logged background tasks."""
import glob
import logging
import os
import sys
import warnings

from utils.constants import LOG_DIR, LOG_FILENAME

warnings.filterwarnings("ignore", category=UserWarning, module=r"plyer\..*")
warnings.filterwarnings("ignore", message=r".*unauthenticated requests.*")
warnings.filterwarnings("ignore", message=r".*dbus package is not installed.*")

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

NOISY_LOGGERS = [
    "httpcore",
    "httpx",
    "huggingface_hub",
    "urllib3",
    "filelock",
    "asyncio",
    "supertonic",
    "fsspec",
]
KEPT_LOG_FILES = 10


def setup_logging():
    """Logs everything to a new file in LOG_DIR, and deletes the oldest log files."""
    os.makedirs(LOG_DIR, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG,
        format='stewart - %(name)s - %(asctime)s: (%(levelname)s) - %(message)s',
        handlers=[
            logging.FileHandler(LOG_FILENAME, encoding="utf-8")
        ]
    )
    _quiet_noisy_libraries()
    _delete_old_log_files()
    logging.debug("Logging system setup ended successfully. Application started")


def enable_logging(enabled: bool):
    """Turns all logging on or off."""
    logging.disable(logging.NOTSET if enabled else logging.CRITICAL)
    if enabled:
        _quiet_noisy_libraries()


def submit_logged(executor, func, *args, **kwargs):
    """executor.submit(func, ...), logging what func raises: the future returned may never be read."""
    def log_failure(future):
        if not future.cancelled() and future.exception() is not None:
            logging.getLogger("tasks").error(f"{getattr(func, '__qualname__', func)} failed", exc_info=future.exception())

    future = executor.submit(func, *args, **kwargs)
    future.add_done_callback(log_failure)
    return future


class _HuggingFaceWarningFilter(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        return not ("unauthenticated requests" in message or "HF_TOKEN" in message)


def _delete_old_log_files():
    log_files = sorted(glob.glob(os.path.join(LOG_DIR, "log_*.log")), key=os.path.getmtime)
    for log_file in log_files[:-KEPT_LOG_FILES]:
        try:
            os.remove(log_file)
        except Exception:
            pass


def _quiet_noisy_libraries():
    """Lowers the log level of the libraries that log too much, and silences Vosk's own logging."""
    for module_name in ("audio.input.vosk_lib", "vosk"):
        module = sys.modules.get(module_name)
        set_level = getattr(module, "SetLogLevel", None) if module is not None else None
        if set_level is not None:
            set_level(-1)
    hf_filter = _HuggingFaceWarningFilter()
    for name in NOISY_LOGGERS:
        noisy_logger = logging.getLogger(name)
        noisy_logger.addFilter(hf_filter)
        noisy_logger.setLevel(logging.ERROR if "huggingface" in name else logging.WARNING)
    http_logger = logging.getLogger("huggingface_hub.utils._http")
    http_logger.setLevel(logging.ERROR)
    http_logger.addFilter(hf_filter)
