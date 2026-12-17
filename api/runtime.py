"""The small things kept across runs: the key-value store and the cache directories."""
import json
import logging
import os
import shutil
import tempfile
import threading
import time

from pathlib import Path

from utils.constants import APP_NAME, USER_CACHE_DIR, USER_STATE_DIR

log = logging.getLogger("runtime")


class Runtime:
    """A small key-value store kept across runs, and the cache directories."""

    def __init__(self):
        self.path = USER_CACHE_DIR
        self.file = USER_STATE_DIR / "runtime.json"
        self._lock = threading.Lock()
        legacy_file = Path.home() / ".cache" / APP_NAME / "runtime.json"  # where it was kept until December 2026
        if not self.file.exists() and legacy_file.exists():
            self.file.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(legacy_file, self.file)
        self._cache = self._load()
        self._cached_dirs = set()

    def _load(self):
        try:
            with open(self.file, encoding="utf-8") as file:
                stored = json.load(file)
        except FileNotFoundError:
            return {}
        except Exception as e:
            log.warning(f"Failed to load runtime file: {e}")
            return {}
        return {key: value for key, value in stored.items() if not key.startswith("tts:")}  # once kept the speech cache

    def _save(self):
        """Writes the store to a new file that then replaces the old one: a crash leaves one or the other, whole."""
        try:
            text = json.dumps(self._cache, indent=2, ensure_ascii=False)
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", dir=self.file.parent, prefix=".runtime-", suffix=".json",
                                             delete=False, encoding="utf-8") as file:
                file.write(text)
            os.replace(file.name, self.file)
        except Exception as e:
            log.error(f"Failed to write runtime file: {e}")

    def write(self, key, value):
        """Stores `value` as `key`, on disk too."""
        with self._lock:
            self._cache[key] = value
            self._save()

    def read(self, key, default=None):
        """What `key` was stored as, else `default`."""
        with self._lock:
            return self._cache.get(key, default)

    def delete(self, key):
        """Forgets `key`."""
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                self._save()

    def mkdir_cache(self, name: str) -> Path:
        """
        Creates a subdirectory in the cache directory (e.g., 'audio', 'images').
        Ensures the path is safe and writable.
        """
        safe_name = Path(name).name
        full_path = self.path / safe_name
        if safe_name in self._cached_dirs:
            return full_path
        try:
            full_path.mkdir(parents=True, exist_ok=True)
            self._cached_dirs.add(safe_name)
            return full_path
        except Exception as e:
            log.warning(f"Failed to create cache subdirectory '{safe_name}': {e}")
            raise

    def cleanup(self, name: str, **kwargs):
        """
        Cleans up the cache subdirectory `name` under flexible conditions.

        Keyword arguments:
            - max_files: int — Keep only the most recent N files.
            - if_file_exists: str | list[str] — Trigger cleanup only if these files exist.
            - only_extensions: list[str] — Only consider files with these extensions (e.g., [".wav", ".json"]).
            - older_than: int — Delete files older than N seconds.
        """
        dir_path = self.path / Path(name).name
        if not dir_path.exists() or not dir_path.is_dir():
            log.warning(f"Directory {dir_path} does not exist for cleanup.")
            return

        files = [path for path in dir_path.iterdir() if path.is_file()]

        if "only_extensions" in kwargs:
            extensions = kwargs["only_extensions"]
            files = [path for path in files if path.suffix in extensions]

        if "if_file_exists" in kwargs:
            targets = kwargs["if_file_exists"]
            if isinstance(targets, str):
                targets = [targets]
            if not any((dir_path / t).exists() for t in targets):
                return

        if "older_than" in kwargs:
            cutoff = time.time() - kwargs["older_than"]
            for path in files:
                if path.stat().st_mtime < cutoff:
                    try:
                        path.unlink()
                        log.info(f"Deleted old file: {path}")
                    except Exception as e:
                        log.warning(f"Failed to delete old file {path}: {e}")
            return

        if "max_files" in kwargs:
            max_files = kwargs["max_files"]
            if len(files) > max_files:
                files.sort(key=lambda path: path.stat().st_mtime)
                for path in files[:-max_files]:
                    try:
                        path.unlink()
                        log.info(f"Deleted excess file: {path}")
                    except Exception as e:
                        log.warning(f"Failed to delete file {path}: {e}")

