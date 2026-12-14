"""
Run with `python -m unittest`. The environment is set before anything imports `api`, which builds the app on
import: temporary config and cache directories, Russian, no speech synthesis.
"""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

_home = Path(tempfile.mkdtemp(prefix="stewart-tests-"))
atexit.register(shutil.rmtree, _home, ignore_errors=True)
(_home / "config").mkdir()
(_home / "config/config.yaml").write_text("audio: {tts: {enable: false}}\nsettings: {animation: false}\n")
os.environ.update(HOME=str(_home), STEWART_LANG="ru", STEWART_CONFIG_DIR=str(_home / "config"),
                  STEWART_CACHE_DIR=str(_home / "cache"), STEWART_DATA_DIR=str(_home / "data"),
                  STEWART_STATE_DIR=str(_home / "state"))
