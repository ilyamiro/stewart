import logging
import os
import glob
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


def logging_clear_files():
    log_files = sorted(glob.glob(os.path.join(LOG_DIR, "log_*.log")), key=os.path.getmtime)
    if len(log_files) > 10:
        for log_file in log_files[:-10]:
            try:
                os.remove(log_file)
            except Exception:
                pass


class HuggingFaceWarningFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        return not ("unauthenticated requests" in msg or "HF_TOKEN" in msg)


def logging_imports_disable():
    for mod_name in ("audio.input.vosk_lib", "vosk"):
        mod = sys.modules.get(mod_name)
        set_level = getattr(mod, "SetLogLevel", None) if mod is not None else None
        if set_level is not None:
            set_level(-1)
    hf_filter = HuggingFaceWarningFilter()
    for name in NOISY_LOGGERS:
        log_obj = logging.getLogger(name)
        log_obj.addFilter(hf_filter)
        if "huggingface" in name:
            log_obj.setLevel(logging.ERROR)
        else:
            log_obj.setLevel(logging.WARNING)
    logging.getLogger("huggingface_hub.utils._http").setLevel(logging.ERROR)
    logging.getLogger("huggingface_hub.utils._http").addFilter(hf_filter)


def logging_setup():
    if not os.path.exists(LOG_DIR):
        os.makedirs(LOG_DIR, exist_ok=True)

    logging.basicConfig(
        level=logging.DEBUG,
        format='stewart - %(name)s - %(asctime)s: (%(levelname)s) - %(message)s',
        handlers=[
            logging.FileHandler(LOG_FILENAME, encoding="utf-8")
        ]
    )

    logging_imports_disable()
    logging_clear_files()
    logging.debug("Logging system setup ended successfully. Application started")


def set_logging(enable: bool):
    logging.disable(logging.NOTSET if enable else logging.CRITICAL)
    if enable:
        logging_imports_disable()


def submit_logged(executor, func, *args, **kwargs):
    """executor.submit(func, ...), logging what func raises: the future returned may never be read."""
    def logged(future):
        if not future.cancelled() and future.exception() is not None:
            logging.getLogger("tasks").error(f"{getattr(func, '__qualname__', func)} failed", exc_info=future.exception())

    future = executor.submit(func, *args, **kwargs)
    future.add_done_callback(logged)
    return future
