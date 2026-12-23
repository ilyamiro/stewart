"""Stewart's entry point: the command line options, then the assistant: voice or text, with the desktop app's server."""

import json
import logging
import os
import random
import socket
import sys
import threading
import time
import traceback

from utils.log import enable_logging, setup_logging
from utils.system import admin, socket_path

setup_logging()
log = logging.getLogger("main")

if admin():
    log.error("The app should not be run with super user (sudo or admin) privileges. Exiting.")
    sys.exit()


def print_help():
    """Prints the usage, with the tools of the plugins."""
    from utils import tools
    listed = "".join(f"  --{tool} ...{' ' * max(1, 18 - len(tool))}A tool of the {plugin} plugin: stewart --{tool} for how\n"
                     for tool, plugin in tools.names().items())
    print(f"""Stewart Voice Assistant

Usage: stewart [OPTIONS]

Options:
  -l, --lang <lang>       Run with specified language code (e.g. 'en', 'ru')
  --set-lang <lang>       Set the language for good (lang.prefix in ~/.config/stewart/config.yaml)
  --text-mode             Force text mode input instead of voice recognition
  --phone ...             Pair the phone app, set alarms on the phone (see utils/phone.py)
  --settings              Answer the desktop app while Stewart is not running: the settings and the saved
                          conversations (see utils/offline.py)
{listed}  -v, --version           Show version and exit
  -h, --help              Show this help message and exit

Environment Variables:
  STEWART_LANG            Language override (e.g. STEWART_LANG=en)
  STEWART_CONFIG_DIR      Custom configuration directory
""")


def handle_cli_options():
    """Does what the options that do not start the assistant ask for, and exits; returns if there is none."""
    if "-h" in sys.argv or "--help" in sys.argv:
        print_help()
        sys.exit(0)

    if "-v" in sys.argv or "--version" in sys.argv:
        from utils.constants import APP_VERSION
        print(f"stewart {APP_VERSION}")
        sys.exit(0)

    arguments = sys.argv[1:]
    while arguments:
        option, *rest = arguments
        if option in ("-l", "--lang", "--set-lang") and rest:
            if option == "--set-lang":
                set_lang_and_exit(rest[0])
            arguments = rest[1:]
        elif option.startswith("--set-lang="):
            set_lang_and_exit(option.split("=", 1)[1])
        elif option == "--text-mode" or not option.startswith("-"):
            arguments = rest
        elif option == "--phone":
            from utils import phone
            try:
                result = phone.run(rest)
                print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False))
            except (ValueError, OSError) as e:
                sys.exit(f"stewart: {e}")
            sys.exit(0)
        elif option == "--settings":
            from utils.offline import serve
            serve()
            sys.exit(0)
        elif option.startswith("--"):  # a plugin's tool, or an error
            from utils import tools
            tools.run(option[2:], rest)
        else:
            sys.exit(f"stewart: unknown option {option}, see stewart --help")


def set_lang_and_exit(lang):
    from utils.settings import set_lang
    try:
        path = set_lang(lang)
    except (ValueError, OSError) as e:
        sys.exit(f"stewart: {e}")
    print(f"Default language set to '{lang}' ({path})")
    sys.exit(0)


handle_cli_options()

from app import App, greeting  # noqa: E402  (imported after the early CLI handling)
from app.server import Server  # noqa: E402
from gui.terminal import Terminal  # noqa: E402
from api import app as app_api  # noqa: E402

STARTUP_AUDIO_DONE = threading.Event()
MICROPHONE_TRIES = 10  # when Stewart starts with the computer, the sound system may not be there yet


def another_runs() -> bool:
    """Whether another Stewart serves the socket: two of them would both do what they hear."""
    with socket.socket(socket.AF_UNIX) as connection:
        try:
            connection.connect(str(socket_path()))
        except OSError:
            return False
    return True


def open_microphone(api, say, resting):
    """The STT, tried again for a while if there is no microphone yet; `resting`: see STT."""
    from audio.input.recognition import STT
    from audio.tts import playback
    for left in reversed(range(MICROPHONE_TRIES)):
        try:
            return STT(api.lang, api.config, say, resting=resting)
        except (OSError, RuntimeError) as e:
            if not left:
                raise
            log.warning(f"No microphone yet: {e}")
            playback.reset()
            time.sleep(2)


def trigger_startup_feedback(api, config, restarted):
    """
    Plays the start-up sound and says the greeting, as `start-up` of the config says, if it is not asleep. `restarted`:
    "language" if it was for another language, which is said instead.
    """
    try:
        startup_config = config.get("start-up", {})
        voice_enable = startup_config.get("voice-enable", True) and not api.asleep
        sound_enable = startup_config.get("sound-enable", True) and restarted != "language"

        sound_path = startup_config.get("sound-path", "data/sounds/startup.wav")
        if not os.path.exists(sound_path):
            from utils.constants import DEFAULT_DATA_DIR
            bundled_sound = DEFAULT_DATA_DIR / "sounds/startup.wav"
            if bundled_sound.exists():
                sound_path = str(bundled_sound)

        from audio.tts.playback import play_audio

        if sound_enable and os.path.exists(sound_path):
            try:
                threading.Thread(target=play_audio, args=(sound_path,), daemon=True, name="StartupSound").start()
            except Exception as e:
                log.warning(f"Startup sound error: {e}")

        if restarted == "language":
            api.say_sync(random.choice(config["answers"]["language"]))
        elif voice_enable:
            answers = startup_config.get("answers", [])
            if answers:
                api.say_sync(greeting.expand(random.choice(answers), config["answers"]))
    except Exception as e:
        log.error(f"Error during startup feedback: {e}")
    finally:
        STARTUP_AUDIO_DONE.set()


def main():
    """Starts the assistant, in voice mode if the microphone can be used, else in text mode."""
    try:
        enable_logging(True)

        if "--text-mode" not in sys.argv and another_runs():
            print("Stewart is already running")
            return

        app = App(app_api)
        restarted = os.environ.pop("STEWART_AWAKE", "")
        server = Server(app)
        terminal = Terminal(app.api.events)
        config = app.api.config

        if "--text-mode" in sys.argv:
            config["settings"]["text-mode"] = True

        stt_result = {}
        stt_thread = None
        if not config["settings"]["text-mode"]:  # loaded meanwhile
            def say(key, **values):
                app.api.say(random.choice(config["answers"][key]).format(**values))

            def init_stt():
                try:
                    stt_result["stt"] = open_microphone(app.api, say, app.api.asleep or bool(restarted))
                except Exception as e:
                    stt_result["error"] = e

            stt_thread = threading.Thread(target=init_stt, daemon=True, name="STT-Init")
            stt_thread.start()

        app.start()
        server.start()
        threading.Thread(target=trigger_startup_feedback, args=(app.api, config, restarted), daemon=True,
                         name="Startup-Audio").start()

        if stt_thread is not None:
            stt_thread.join()
            if "stt" not in stt_result:
                log.warning(f"STT initialization failed, falling back to text mode: {stt_result.get('error')}")
                config["settings"]["text-mode"] = True
                app.api.wake()  # there is nothing to be called by
        if config["settings"]["text-mode"]:
            app.type_in()
            return

        stt = stt_result["stt"]
        app.api.events.publish("status", microphones=stt.microphones())
        STARTUP_AUDIO_DONE.wait(timeout=15)
        if config["settings"]["animation"]:
            terminal.animate()
        app.listen(stt)

    except Exception as e:
        log.error(f"App loop ended with error: {e}: \n{traceback.format_exc()}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
