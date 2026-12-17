
import json
import logging
import os
import random
import sys
import threading
import time
import traceback

from utils.log import logging_setup, set_logging
from utils.system import admin

logging_setup()
log = logging.getLogger("main")

if admin():
    log.error("The app should not be run with super user (sudo or admin) privileges. Exiting.")
    sys.exit()


def parse_cli_early():
    if "-h" in sys.argv or "--help" in sys.argv:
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


parse_cli_early()

from app import App, greeting  # noqa: E402  (imported after the early CLI handling)
from app.server import Server  # noqa: E402
from gui.terminal import Terminal  # noqa: E402
from api import app as iapp  # noqa: E402

STARTUP_AUDIO_DONE = threading.Event()


def trigger_startup_feedback(api, config):
    try:
        startup_cfg = config.get("start-up", {})
        voice_enable = startup_cfg.get("voice-enable", True)
        sound_enable = startup_cfg.get("sound-enable", True)

        sound_path = startup_cfg.get("sound-path", "data/sounds/startup.wav")
        if not os.path.exists(sound_path):
            from utils.constants import DEFAULT_DATA_DIR
            candidate = DEFAULT_DATA_DIR / "sounds/startup.wav"
            if candidate.exists():
                sound_path = str(candidate)

        from audio.tts.synthesis import play_audio

        if sound_enable and os.path.exists(sound_path):
            try:
                threading.Thread(target=play_audio, args=(sound_path,), daemon=True, name="StartupSound").start()
            except Exception as e:
                log.warning(f"Startup sound error: {e}")

        if voice_enable:
            answers = startup_cfg.get("answers", [])
            if answers:
                api.say_sync(greeting.expand(random.choice(answers), config["answers"]))
    except Exception as e:
        log.error(f"Error during startup feedback: {e}")
    finally:
        STARTUP_AUDIO_DONE.set()


def main():
    try:
        set_logging(True)

        app = App(iapp)
        server = Server(app)
        terminal = Terminal(app.api.events)
        config = app.api.config

        if "--text-mode" in sys.argv:
            config["settings"]["text-mode"] = True

        if config["settings"]["text-mode"]:
            app.start()
            server.start()
            audio_thread = threading.Thread(
                target=trigger_startup_feedback,
                args=(app.api, config),
                daemon=True,
                name="Startup-Audio"
            )
            audio_thread.start()
            app.run()
        else:
            stt_result = {}

            def say(key, **values):
                app.api.say(random.choice(config["answers"][key]).format(**values))

            def init_stt():
                try:
                    from audio.input.recognition import STT
                    stt_result["stt"] = STT(app.api.lang, app.api.config, say)
                except Exception as e:
                    stt_result["error"] = e

            stt_thread = threading.Thread(target=init_stt, daemon=True, name="STT-Init")
            stt_thread.start()

            app.start()
            server.start()

            audio_thread = threading.Thread(
                target=trigger_startup_feedback,
                args=(app.api, config),
                daemon=True,
                name="Startup-Audio"
            )
            audio_thread.start()

            stt_thread.join()

            if "error" in stt_result or "stt" not in stt_result:
                log.warning(f"STT initialization failed, falling back to text mode: {stt_result.get('error')}")
                config["settings"]["text-mode"] = True
                app.run()
                return

            stt = stt_result["stt"]
            app.api.events.publish("status", microphones=stt.microphones())

            STARTUP_AUDIO_DONE.wait(timeout=15)

            stt.flush()

            if config["settings"]["animation"]:
                terminal.animate()

            app.run(stt, None)

            last_time = time.time()
            while True:
                request = app.wait_for_wake()
                elapsed_time = time.time() - last_time
                if request:
                    app.handle(request)
                elif elapsed_time < 600:
                    app.api.say(random.choice(config["answers"]["default"]))
                elif elapsed_time < 3600:
                    app.api.say(random.choice(config["answers"]["short_away"]))
                elif elapsed_time < 7200:
                    app.api.say(random.choice(config["answers"]["under_hour"]))
                elif elapsed_time < 21600:
                    app.api.say(random.choice(config["answers"]["over_hour"]))
                elif elapsed_time < 43200:
                    app.api.say(random.choice(config["answers"]["multiple_hours"]))
                else:
                    app.api.say(random.choice(config["answers"]["half_day"]))

                app.run(stt)
                last_time = time.time()

    except Exception as e:
        log.error(f"App loop ended with error: {e}: \n{traceback.format_exc()}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
