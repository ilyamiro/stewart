"""
Run with `python -m unittest discover -s tests -t .`. The environment is set before anything imports utils.constants, which
reads the directories from it: temporary config and cache directories, Russian, no speech synthesis.
"""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

if "utils.constants" in sys.modules:
    # `python -m unittest` alone imports api and app first, with the real config, cache and conversations.
    print("Run the tests with: python -m unittest discover -s tests -t .")  # api silences stderr while it starts
    sys.exit(1)

_home = Path(tempfile.mkdtemp(prefix="stewart-tests-"))
atexit.register(shutil.rmtree, _home, ignore_errors=True)
(_home / "config").mkdir()
(_home / "config/config.yaml").write_text("audio: {tts: {enable: false}}\nsettings: {animation: false}\n")
os.environ.update(HOME=str(_home), STEWART_LANG="ru", STEWART_CONFIG_DIR=str(_home / "config"),
                  STEWART_CACHE_DIR=str(_home / "cache"), STEWART_DATA_DIR=str(_home / "data"),
                  STEWART_STATE_DIR=str(_home / "state"))
