import logging
import random
import sys
import threading
import time
import os
import re
import json
import signal
import concurrent.futures
from datetime import datetime
from pathlib import Path

from utils import *
from data.constants import CONFIG_FILE, PROJECT_DIR, PLUGINS_DIR

log = logging.getLogger("app")


class App:
    def __init__(self, api):
        self.api = api
        self.config = getattr(api, "config", {}) or {}
        self.lang = getattr(api, "lang", "ru")
        self._action_executor = concurrent.futures.ThreadPoolExecutor(max_workers=8, thread_name_prefix="stewart-action")

    @staticmethod
    def decorator(func):
        def wrapper(self, *args, **kwargs):
            self.api.load_plugins()
            self.api.__run_hooks__(self.api.__pre_init_callbacks__)
            self.config = self.api.config
            self.lang = self.api.lang
            func(self, *args, **kwargs)
            self.api.__run_hooks__(self.api.__post_init_callbacks__)
            self.api.add_func_for_search(self.protocol, self.stop, self.repeat, self.grammar_restrict, self.sleep)
        return wrapper

    @decorator
    def start(self, start_time):
        self.trigger_timed_needed = self.config["settings"]["trigger"]["trigger-mode"] != "disabled"
        self.tree_init()

    def run(self, stt=None, last_time=None):
        self.running = True

        if not self.config["settings"]["text-mode"]:
            self.stt = stt
            self.last_time = time.time()

            if self.config.get("audio", {}).get("stt", {}).get("speech-mode-restricted", False) and getattr(self.stt, "backend", "vosk") == "vosk":
                grammar_path = self.get_or_create_grammar_file()
                self.stt.recognizer = self.stt.set_grammar(
                    str(grammar_path),
                    self.stt.create_new_recognizer()
                )
                log.info(f"Initialized Vosk STT in restricted grammar mode from: {grammar_path}")

            if self.stt and hasattr(self.stt, "set_command_vocabulary"):
                triggers = self.config.get("settings", {}).get("trigger", {}).get("triggers", ["stewart"])
                self.stt.set_command_vocabulary(self.api.manager, triggers=triggers)

            if hasattr(self.stt, "flush"):
                self.stt.flush()

            self.recognition()
        else:
            try:
                while self.running:
                    user_input = input("Input: ").strip()
                    if not user_input:
                        continue
                    if user_input.lower() in ("exit", "quit", ":q"):
                        self.running = False
                        break
                    if user_input.lower().startswith("lang ") or user_input.lower().startswith(":lang "):
                        new_lang = user_input.split()[-1].lower()
                        from utils.system import set_lang
                        target = set_lang(new_lang)
                        print(f"Default language set to '{new_lang}' in {target}. Please restart Stewart to apply.")
                        continue
                    self.process_trigger_no_voice(user_input)
            except (EOFError, KeyboardInterrupt):
                self.running = False

    def recognition(self):
        threshold = int(self.config["settings"]["inactivity-threshold"])
        was_speaking = False
        while self.running:
            if time.time() - self.last_time > threshold:
                self.running = False
            data = self.stt.stream.read(1024, exception_on_overflow=False)

            if getattr(self.api, "is_speaking", False):
                was_speaking = True
                continue
            elif was_speaking:
                was_speaking = False
                if hasattr(self.stt, "flush"):
                    self.stt.flush()
                continue

            for word in self.stt.listen(data):
                self.process_trigger(word)

    def handle(self, request):
        if not request:
            if self.config["settings"]["trigger"]["trigger-mode"] != "disabled":
                self.api.__no_command_default__(context=None, history=None)
            return

        try:
            from gui.animation import set_user_text
            set_user_text(request.strip())
        except Exception:
            pass

        self.api.eventLogger.record(self.api.Event(
            "user_request",
            {"request": request}
        ))

        result, execution_time = track_time(lambda: self.api.manager.find(request))
        if result:
            self.last_time = time.time()

            if len(result) == 1:
                command = result[0]
                cmd_obj = command[0]

                print(f"✓ ⚡ Executing: {cmd_obj.action} ({' '.join(cmd_obj.keywords)})")
                action_res = self.do(command, request=request)

                if command[0].responses and not command[0].tts:
                    answer = random.choice(command[0].responses)
                    print(f'Stewart: "{answer}"')
                    self.api.say(answer)
                elif not command[0].tts:
                    answers_list = self.config.get("answers", {}).get("multi", ["Done, Sir."])
                    answer = random.choice(answers_list)
                    print(f'Stewart: "{answer}"')
                    self.api.say(answer)
            else:
                for command in result:
                    print(f"✓ ⚡ Executing: {command[0].action} ({' '.join(command[0].keywords)})")
                    self.do(command, request=request)

                if all(not command[0].tts for command in result):
                    answers_list = self.config.get("answers", {}).get("multi", ["Done, Sir."])
                    answer = random.choice(answers_list)
                    print(f'Stewart: "{answer}"')
                    self.api.say(answer)

            result_visual = {" ".join(cmd[0].keywords): cmd[1] for cmd in result}
            self.api.eventLogger.record(self.api.Event(
                "command_detected",
                {
                    "user_request": request,
                    "commands": result_visual,
                }
            ))

        else:
            self.api.__no_command_callback__(context=request, history=self.api.eventLogger.history)

        self.api.eventLogger.length(self.config["settings"]["max-history-length"])

    def process_trigger(self, request):
        if self.trigger_timed_needed:
            trigger, result = self.remove_trigger_word(request)
            if result != "blank":
                try:
                    from gui.animation import set_user_text
                    set_user_text(request.strip() if request.strip() else trigger)
                except Exception:
                    pass
                if self.config["settings"]["trigger"]["trigger-mode"] == "timed":
                    self.trigger_timed_needed = False
                    self.trigger_counter(int(self.config["settings"]["trigger"]["trigger-time"]))
                self.handle(result)
        else:
            try:
                from gui.animation import set_user_text
                set_user_text(request.strip())
            except Exception:
                pass
            self.handle(request)

    def process_trigger_no_voice(self, request):
        trigger, result = self.remove_trigger_word(request)
        if result != "blank":
            try:
                from gui.animation import set_user_text
                set_user_text(request.strip() if request.strip() else trigger)
            except Exception:
                pass
            self.handle(result)
        else:
            try:
                from gui.animation import set_user_text
                set_user_text(request.strip())
            except Exception:
                pass
            self.handle(request)

    def remove_trigger_word(self, request):
        req_clean = request.strip().lower()
        if not req_clean:
            return "blank", "blank"

        greetings = {"hey", "hi", "ok", "okay", "привет", "хей", "эй", "слушай"}
        tokens = req_clean.split()
        if not tokens:
            return "blank", "blank"

        if tokens[0] in greetings and len(tokens) > 1:
            tokens = tokens[1:]

        if len(tokens) >= 2 and tokens[0] == "stew" and tokens[1] in ("art", "ward", "ert"):
            tokens = ["stewart"] + tokens[2:]

        configured_triggers = self.config.get("settings", {}).get("trigger", {}).get("triggers", [])
        all_triggers = list(configured_triggers)
        for standard in ("стюарт", "стюард", "stewart", "steward", "stuart", "stewert"):
            if standard not in all_triggers:
                all_triggers.append(standard)

        for trigger in all_triggers:
            trig_clean = trigger.strip().lower()
            if tokens[0] == trig_clean:
                return trig_clean, " ".join(tokens[1:]).strip()

        cleaned_str = " ".join(tokens)
        for trigger in all_triggers:
            trig_clean = trigger.strip().lower()
            if cleaned_str == trig_clean:
                return trig_clean, ""
            if cleaned_str.startswith(trig_clean + " "):
                return trig_clean, cleaned_str[len(trig_clean) + 1:].strip()
            if trig_clean in cleaned_str:
                parts = cleaned_str.split(trig_clean, 1)
                return trig_clean, parts[1].strip()

        from audio.input.corrector import fast_damerau_levenshtein
        first = tokens[0]
        for trigger in all_triggers:
            trig_clean = trigger.strip().lower()
            if abs(len(first) - len(trig_clean)) <= 2:
                d = fast_damerau_levenshtein(first, trig_clean, max_dist=2)
                if d <= 1 or (len(trig_clean) >= 6 and d <= 2):
                    return trig_clean, " ".join(tokens[1:]).strip()

        return "blank", "blank"

    def trigger_counter(self, times):
        trigger_word_countdown_thread = threading.Timer(times, self.trigger_timed_needed)
        trigger_word_countdown_thread.start()

    def trigger_change(self):
        self.trigger_timed_needed = True

    def tree_init(self):
        commands = self.config["commands"]["default"]
        commands_repeat = self.config["commands"]["repeat"]

        for command in commands:
            self.add_command(
                command["command"],
                command["action"],
                command.get("parameters", {}),
                command.get("responses", []),
                command.get("synonyms", {}),
                command.get("equivalents", []),
                command.get("tts", False),
                command.get("continues", False)
            )

        for repeat in commands_repeat:
            param_key = repeat.get("parameter")
            if not param_key:
                action_name = repeat.get("action", "")
                if action_name == "browser":
                    param_key = "url"
                elif action_name in ("hotkey", "key"):
                    param_key = "hotkey"
                else:
                    param_key = "command"

            for key in repeat.get("links", {}):
                add = [key,] if key.count(" ") == 0 else key.split()
                self.add_command(
                    [*repeat.get("command", []), *add],
                    repeat.get("action"),
                    {param_key: repeat.get("links", {}).get(key)},
                    [],
                    repeat.get("synonyms"),
                )

        if hasattr(self.api, "tool_registry"):
            self.api.tool_registry.sync_from_app(self.api)
            self.api.tool_registry.sync_from_mcp()

    def add_command(self, com: list, action: str, parameters: dict = None, responses: list = None,
                    synonyms: dict = None, equivalents: list = None, tts: bool = False, continues: bool = False):
        if equivalents is None:
            equivalents = []

        command = self.api.manager.Command(
            keywords=com,
            action=action,
            parameters=parameters,
            responses=responses,
            synonyms=synonyms,
            equivalents=equivalents,
            tts=tts,
            continues=continues
        )

        self.api.manager.add(command)

    def do(self, command, request=""):
        cmd_obj = command[0]
        ctx = command[1] if (len(command) > 1 and command[1]) else request
        action = getattr(cmd_obj, "_action_callable", None)
        if action is None:
            action = self.find_action(cmd_obj.action)
            cmd_obj._action_callable = action
        if not action:
            return {"status": "error", "error": f"Action '{cmd_obj.action}' not found"}
        future = self._action_executor.submit(
            action,
            command=cmd_obj,
            context=ctx,
            history=self.api.eventLogger.history
        )
        is_query = (getattr(cmd_obj, "is_query", False) or
                    getattr(action, "is_query", False) or
                    cmd_obj.action.startswith(("studieplus_", "study_", "gmail_")))
        if is_query:
            try:
                query_result = future.result(timeout=10.0)
                return query_result if query_result is not None else {"status": "success", "action": cmd_obj.action}
            except Exception as e:
                return {"status": "error", "error": str(e)}

        return {"status": "success", "action": cmd_obj.action, "context": command[1]}

    def find_action(self, name):
        action = self.api.__actions__.get(name)
        if action is not None:
            return action
        if hasattr(self.api, "tool_registry") and self.api.tool_registry:
            tool = self.api.tool_registry.get(name)
            if tool:
                return tool.func
        return None

    def get_or_create_grammar_file(self) -> Path:
        from data.constants import USER_DATA_DIR, PROJECT_DIR
        lang = getattr(self, "lang", None) or getattr(self.api, "lang", "ru")
        grammar_dirs = [
            USER_DATA_DIR / "grammar",
            Path(PROJECT_DIR) / "data/grammar",
        ]
        for gdir in grammar_dirs:
            candidate = gdir / f"grammar-{lang}.txt"
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
        return self.grammar_recognition_restricted_create()

    def grammar_recognition_restricted_create(self) -> Path:
        from data.constants import USER_DATA_DIR, PROJECT_DIR
        lang = getattr(self, "lang", None) or getattr(self.api, "lang", "ru")
        triggers = self.config.get("settings", {}).get("trigger", {}).get("triggers") or ["stewart", "стюарт"]
        restricted_add = self.config.get("audio", {}).get("stt", {}).get("restricted-add-line", "") or ""
        rec_str = self.api.manager.construct_recognizer_string() if hasattr(self.api, "manager") and self.api.manager else ""
        content = '["' + " ".join(triggers) + ((" " + restricted_add.strip()) if restricted_add.strip() else "") + ((" " + rec_str.strip()) if rec_str.strip() else "") + '"]'

        for target_dir in [USER_DATA_DIR / "grammar", Path(PROJECT_DIR) / "data/grammar"]:
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
                target_path = target_dir / f"grammar-{lang}.txt"
                with open(target_path, "w", encoding="utf-8") as file:
                    file.write(content)
                log.info(f"Created restricted grammar file at: {target_path}")
                return target_path
            except Exception as e:
                log.warning(f"Could not write grammar file to {target_dir}: {e}")

        fallback = Path(f"/tmp/stewart-grammar-{lang}.txt")
        with open(fallback, "w", encoding="utf-8") as file:
            file.write(content)
        return fallback

    def grammar_restrict(self, **kwargs):
        if not self.config.get("settings", {}).get("text-mode", False):
            if getattr(self.stt, "backend", "vosk") == "vosk":
                cmd = kwargs.get("command")
                way = cmd.parameters.get("way", "on") if cmd and hasattr(cmd, "parameters") and isinstance(cmd.parameters, dict) else "on"
                match way:
                    case "on":
                        # Enable free speech / unrestricted mode
                        self.stt.recognizer = self.stt.create_new_recognizer()
                        self.config.setdefault("audio", {}).setdefault("stt", {})["speech-mode-restricted"] = False
                        log.info("Switched Vosk STT to unrestricted free speech mode")
                    case "off":
                        # Disable free speech / enable restricted mode
                        grammar_path = self.get_or_create_grammar_file()
                        self.stt.recognizer = self.stt.set_grammar(
                            str(grammar_path),
                            self.stt.create_new_recognizer()
                        )
                        self.config.setdefault("audio", {}).setdefault("stt", {})["speech-mode-restricted"] = True
                        log.info(f"Switched Vosk STT to restricted mode with grammar: {grammar_path}")
            else:
                log.info(f"STT backend '{getattr(self.stt, 'backend', 'unknown')}' is already unrestricted")
        else:
            self.api.say("voice recognition is not active, sir")

    def add_custom_word(self, word) -> int:
        """
        Adds one or more custom words to the Vosk model vocabulary, recompiles the model,
        and regenerates the active grammar if restricted mode is enabled.
        """
        if not hasattr(self, "stt") or not self.stt or getattr(self.stt, "backend", "vosk") != "vosk":
            log.info("Custom word addition is currently configured for Vosk STT models.")
            return 0

        added = self.stt.add_vocabulary(word)
        if added > 0 and self.config.get("audio", {}).get("stt", {}).get("speech-mode-restricted", False):
            grammar_path = self.grammar_recognition_restricted_create()
            self.stt.recognizer = self.stt.set_grammar(str(grammar_path), self.stt.create_new_recognizer())
        return added

    def repeat(self, **kwargs):
        self.handle(self.history[-1].get("request"))

    @staticmethod
    def stop(**kwargs):
        os.kill(os.getpid(), signal.SIGKILL)

    def sleep(self, **kwargs):
        self.running = False

    def protocol(self, **kwargs):
        for command in kwargs["command"].parameters["protocol"]:
            self.find_action(command["action"])(command=self.api.Command(
                keywords=kwargs["command"].keywords,
                action=command["action"],
                parameters=command["parameters"]
            ))
