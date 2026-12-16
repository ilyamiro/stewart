import concurrent.futures
import functools
import inspect
import logging
import os
import random
import signal
import threading
import time
from pathlib import Path

from api.shown import Failure, Result, Shown
from app import follow_up, wake
from app.early import EarlyCommands, Ran
from app.patience import Held
from audio.input.loudness import bands
from utils.constants import BUILD, DEFAULT_CONFIG_DIR, PROJECT_DIR, USER_DATA_DIR
from utils.log import submit_logged
from utils.system import load_yaml

log = logging.getLogger("app")

CHUNK = 1024  # samples read from the microphone at once
SAMPLE_RATE = 16000


def _takes(function, name) -> bool:
    """Whether `function` can be called with the keyword argument `name`."""
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(parameter.kind is parameter.VAR_KEYWORD or parameter.name == name for parameter in parameters)


class App:
    """The assistant loop: listens (or reads text), strips the wake word, matches commands and runs actions."""

    def __init__(self, api):
        self.api = api
        self.config = api.config
        self.lang = api.lang
        self.stt = None
        self._action_executor = concurrent.futures.ThreadPoolExecutor(max_workers=8, thread_name_prefix="stewart-action")
        self.early = EarlyCommands(self)
        self._voice_shown = False
        self._last_command = None  # (Command, monotonic timestamp) for short follow-ups

    def start(self):
        """Loads plugins and the command set; call once before run()."""
        self.api.load_plugins()
        self.api.add_commands("core", load_yaml(str(DEFAULT_CONFIG_DIR / "commands.yaml")), self.config.get("commands"))
        for builtin in (self.protocol, self.stop, self.repeat, self.repeat_answer, self.grammar_restrict, self.sleep):
            self.api.action(builtin)
        self.trigger_timed_needed = self.config["settings"]["trigger"]["trigger-mode"] != "disabled"
        self.api.events.subscribe(self._on_setting)
        for hook in self.api.start_hooks:
            hook()

    def _on_setting(self, event):
        if event.type == "setting" and event.details["key"] == "settings.trigger.trigger-mode":
            self.trigger_timed_needed = event.details["value"] != "disabled"

    def run(self, stt=None, last_time=None):
        self.running = True

        if not self.config["settings"]["text-mode"]:
            self.stt = stt
            self.last_time = time.time()

            stt_config = self.config.setdefault("audio", {}).setdefault("stt", {})
            if stt_config.get("speech-mode-restricted", False) and self.api.request_handlers:
                stt_config["speech-mode-restricted"] = False
                self.stt.switch_to_unrestricted()
            if stt_config.get("speech-mode-restricted", False) and getattr(self.stt, "backend", "vosk") == "vosk":
                grammar_path = self.get_or_create_grammar_file()
                self.stt.switch_to_restricted(str(grammar_path))
                log.info(f"Initialized Vosk STT in restricted grammar mode from: {grammar_path}")

            self.stt.set_command_vocabulary(self.api.manager, triggers=wake.words(self.config))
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

    def _show_voice(self, data, speaking):
        """Shows in the desktop app how loud the user speaks, and once that they have stopped."""
        if speaking or self._voice_shown:
            self.api.events.publish("voice", bands=bands(data) if speaking else [])
        self._voice_shown = speaking

    def recognition(self):
        was_speaking = False
        early = self._early_execution_enabled()
        api = self.api
        stt = self.stt
        stream_read = stt.stream.read
        stt_listen = stt.listen
        stt_flush = getattr(stt, "flush", None)
        stt_partial = getattr(stt, "partial", None)
        early_cmds = self.early
        held = Held(self)
        heard = ""
        api.events.publish("status", mic="listening")
        try:
            while self.running:
                if time.time() - self.last_time > self.config["settings"]["inactivity-threshold"]:
                    self.running = False
                data = stream_read(CHUNK, exception_on_overflow=False)

                if api.is_speaking:
                    was_speaking = True
                    self._show_voice(data, False)
                    continue
                elif was_speaking:
                    was_speaking = False
                    if stt_flush is not None:
                        stt_flush()
                    continue

                for text in stt_listen(data):
                    held.add(text)
                self._show_voice(data, stt.hearing)
                words = stt_partial() if stt_partial is not None else None
                # Whisper on a processor has no partial transcripts; it hears speech, not any sound.
                if held.is_over(CHUNK / SAMPLE_RATE, stt.hearing if words is None else words, stt.hearing):
                    self.process_trigger(held.take(), early=early_cmds.take())
                    early_cmds.finish()
                    partial = ""
                else:
                    partial = f"{held.text} {words or ''}".strip()
                    if early:
                        early_cmds.update(partial)
                if partial != heard:
                    heard = partial
                    api.events.publish("partial", text=partial)
        finally:
            self._show_voice(b"", False)
            early_cmds.finish()

    def wait_for_wake(self) -> str:
        """
        After run() ended by inactivity or "sleep": listens until the user calls, and returns the request said
        along with the wake word ("" if none). With the wake word disabled, any speech is a call.
        """
        self.api.events.publish("status", mic="asleep")
        stt = self.stt
        need_wake_word = self.config["settings"]["trigger"]["trigger-mode"] != "disabled"
        was_speaking = False
        buffer = b""
        stt.flush()
        while True:
            data = stt.stream.read(1024 if need_wake_word else 512, exception_on_overflow=False)
            if self.api.is_speaking:
                was_speaking = True
                buffer = b""
                self._show_voice(data, False)
            elif was_speaking:
                was_speaking = False
                stt.flush()
            elif need_wake_word:
                for text in stt.listen(data):
                    trigger, request = self.remove_trigger_word(text)
                    if trigger != "blank":
                        self._show_voice(data, False)
                        return request
                self._show_voice(data, stt.hearing)
            elif stt.vad(data):
                buffer += data
                self._show_voice(data, True)
            else:
                self._show_voice(data, False)
                if len(buffer) > 6000 and stt.check_speaker(buffer):
                    return ""
                buffer = b""

    def _early_execution_enabled(self) -> bool:
        """Running commands before the utterance ends needs partial transcripts, which Whisper has not, and no
        speaker check (only Vosk's final transcript carries the speaker)."""
        return (self.config["settings"].get("early-execution", True)
                and getattr(self.stt, "backend", None) in ("vosk", "gigaam")
                and hasattr(self.stt, "partial")
                and not self.config.get("audio", {}).get("stt", {}).get("speaker-recognition"))

    def request_from_transcript(self, text):
        """The request in a voice transcript, without the wake word; None while a wake word is needed and missing."""
        if self.trigger_timed_needed:
            _, result = self.remove_trigger_word(text)
            return None if result == "blank" else result
        return text

    def handle(self, request, early=None, addressed=True, typed=False, via=None):
        """
        Runs the commands in `request`, unless a request handler takes it over; `early` lists those of it already run
        (app.early.Ran, or (command, context) pairs), `addressed` tells whether the user was certainly talking to the
        assistant, `typed` whether the request was written in the desktop app, and `via` "phone" if it came from the
        phone app. The actions run one after another, in the order said, and what they came to is said once they ended.
        """
        early = [Ran(*ran) for ran in early or []]
        if not request and not early:
            if self.config["settings"]["trigger"]["trigger-mode"] != "disabled":
                self.api.acknowledge()
            return
        raw_request = request
        request = self._in_right_layout(raw_request)
        if not typed and not early:
            request = self._with_follow_up(request)

        try:
            from gui.animation import set_user_text
            set_user_text(raw_request.strip())
        except Exception:
            pass

        self.api.events.record(self.api.Event(
            "user_request",
            {"request": request}
        ))
        initial_trace = {"build": BUILD}
        if request.strip() != raw_request.strip():
            initial_trace["read_as"] = request.strip()
        message = self.api.conversations.add("user", text=raw_request.strip(), trace=initial_trace,
                                             **({"via": via} if via else {}))
        self.api.handling(message)
        runs = []  # (command, Shown, future of its action) in the order said
        for ran in early:
            shown = ran.shown or Shown(self.api.conversations, ran.command)
            message = shown.add("running")
            future = ran.future if ran.shown else self._ended()
            self._show_result(message, future)
            runs.append((ran.command, shown, future))

        manager = self.api.manager
        tokens, matches, remaining = manager.parse(request)  # remaining: (command, context, the part it was said in)
        self.api.trace(commands=[" ".join(match.command.keywords) for match, _ in matches],
                       unaccounted=manager.unaccounted(self._without_wake_words(tokens), matches,
                                                       self.api.lang_utils.is_quantity))
        if self._taken_over(request, tokens, matches, early, addressed, typed):
            self._last_command = None
            self.last_time = time.time()
            self.api.events.trim(self.config["settings"]["max-history-length"])
            return

        for ran in early:
            for i, (cmd, ctx, _) in enumerate(remaining):
                if cmd is ran.command:
                    if ctx != ran.context:
                        log.warning(f"'{cmd.action}' ran early with context '{ran.context}'; the full transcript gives '{ctx}'")
                    del remaining[i]
                    break
        commands = [[ran.command, ran.context] for ran in early] + remaining
        self.api.trace(route="commands" if commands else "nothing",
                       **({} if commands else {"why": "no command found" + ("" if addressed else ", and no wake word")}))

        if commands:
            self.last_time = time.time()
            last_cmd = commands[-1][0]
            if not last_cmd.exact and not last_cmd.continues and last_cmd.follow_up:
                self._last_command = (last_cmd, time.monotonic())

            last = next((future for _, _, future in reversed(runs) if future is not None), None)
            for command, context, said in remaining:
                print(f"✓ ⚡ Executing: {command.action} ({' '.join(command.keywords)})")
                shown = Shown(self.api.conversations, command, said)
                message = shown.add("running")
                future = self.do([command, context], request=said, shown=shown, after=last)
                self._show_result(message, future)
                runs.append((command, shown, future))
                last = future or last
            if last is None:
                self._confirm(runs)
            else:  # each action waits for the one before it: once the last has ended, they all have
                last.add_done_callback(lambda _: self._confirm(runs))

            result_visual = {" ".join(cmd[0].keywords): cmd[1] for cmd in commands}
            self.api.events.record(self.api.Event(
                "command_detected",
                {
                    "user_request": request,
                    "commands": result_visual,
                }
            ))

        elif self.config["settings"]["react-no-command"]:
            self._last_command = None
            self.api.acknowledge()
        else:
            self._last_command = None
            self.api.conversations.add("unmatched")

        self.api.events.trim(self.config["settings"]["max-history-length"])

    def _with_follow_up(self, request: str) -> str:
        """Resolves short follow-ups to the previous voice command ("и телеграм", "same for browser", "ещё на 10")."""
        if not self._last_command or self._understood(request):
            return request
        last_cmd, when = self._last_command
        if time.monotonic() - when > follow_up.WINDOW:
            return request
        return follow_up.resolve(request, last_cmd, self.api.manager, self.api.lang_utils.is_quantity,
                                 wake.words(self.config))

    def _in_right_layout(self, request) -> str:
        """`request`, or what it reads in the other keyboard layout if only that is a command ("cnjg" is "стоп")."""
        other_layout = getattr(self.api.lang_utils, "other_layout", None)
        if other_layout and not self._understood(request):
            other = other_layout(request)
            if other != request and self._understood(other):
                return other
        return request

    def _understood(self, request) -> bool:
        tokens, matches = self.api.manager.match(request)
        return self.api.manager.understood(self._without_wake_words(tokens), matches, self.api.lang_utils.is_quantity)

    def _without_wake_words(self, tokens) -> list:
        return wake.without(tokens, wake.words(self.config))

    @staticmethod
    def _ended():
        """A future already done, of an action that ran without one (in tests)."""
        future = concurrent.futures.Future()
        future.set_result(None)
        return future

    def _confirm(self, runs):
        """
        Says what the commands of a request came to, once their actions have ended, in the order said: what an action
        answered (app.Result), why it failed (app.Failure) or that it failed; if none did either, the command's fixed
        response.
        """
        failed = random.choice(self.config["answers"]["failed"])
        answers = []
        for command, _, future in runs:
            error = future.exception() if future is not None else LookupError("There is no such action")
            if error:
                answer = str(error) if isinstance(error, Failure) and str(error) else failed
            elif isinstance(result := future.result(), Result) and result.say is not None:
                answer = result.say
            elif command.tts:  # a plugin's action written before results: it spoke itself
                answer = ""
            else:
                continue
            if answer not in answers:
                answers.append(answer)
        if not answers:
            answers = [random.choice(runs[0][0].responses) if len(runs) == 1 and runs[0][0].responses
                       else random.choice(self.config["answers"]["multi"])]
        for answer in filter(None, answers):
            print(f'Stewart: "{answer}"')
            self.api.say(answer)

    def _show_result(self, message, future):
        """Shows how the action started by do() ended."""
        if future is None:
            self.api.conversations.update(message, state="error", output="There is no such action")
            return

        def finished(future):
            error = future.exception()
            self.api.conversations.update(message, state="error" if error else "done", output=str(error or ""))
        future.add_done_callback(finished)

    def _taken_over(self, request, tokens, matches, early, addressed, typed) -> bool:
        """Offers the request, without the wake word and the commands run early, to the request handlers."""
        if not self.api.request_handlers:
            return False
        tokens = self._without_wake_words(tokens)
        if early:
            for ran in early:
                if matches and matches[0][0].command is ran.command:
                    matches = matches[1:]
            tokens = [t for t in tokens if matches and t.index >= matches[0][0].start]
        if not tokens:
            return False
        understood = self.api.manager.understood(tokens, matches, self.api.lang_utils.is_quantity)
        rest = request if typed else " ".join(t.text for t in tokens)
        commands = [match.command for match, _ in matches]
        return any(handler(rest, commands=commands, understood=understood, addressed=addressed, typed=typed)
                   for handler in self.api.request_handlers)

    def process_trigger(self, request, early=None):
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
                self.handle(result, early)
        else:
            try:
                from gui.animation import set_user_text
                set_user_text(request.strip())
            except Exception:
                pass
            timed = self.config["settings"]["trigger"]["trigger-mode"] == "timed"  # the wake word was said before
            self.handle(request, early, addressed=timed or self.remove_trigger_word(request)[0] != "blank")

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
        """(the wake word said, the request without it), or ("blank", "blank"): see app.wake.remove()."""
        return wake.remove(request, wake.words(self.config), self._understood)

    def trigger_counter(self, times):
        trigger_word_countdown_thread = threading.Timer(times, self.trigger_change)
        trigger_word_countdown_thread.start()

    def trigger_change(self):
        self.trigger_timed_needed = True

    def do(self, command, request="", shown=None, after=None):
        """
        Runs the action of a matched (command, context) pair in the action thread pool, once the future `after`, that of
        the action said before it, is done. An action without a context gets `request`, the words the command was said
        in ("ten percent louder"). Returns its future, whose result is what the action returned, or None if there is no
        such action. `shown` is how the desktop app shows it: the action is given it too if it takes `shown`, and what
        it returns is added to it.
        """
        cmd_obj = command[0]
        ctx = command[1] if (len(command) > 1 and command[1]) else request
        action = self.api.find_action(cmd_obj.action_key)
        if not action:
            log.warning(f"Action '{cmd_obj.action}' not found")
            return None
        shown = shown or Shown(self.api.conversations, cmd_obj, request)
        arguments = {"command": cmd_obj, "context": ctx, "history": self.api.events.history}
        if _takes(action, "shown"):
            arguments["shown"] = shown

        @functools.wraps(action)
        def run(**arguments):
            if after is not None:
                concurrent.futures.wait([after])
            try:
                result = action(**arguments)
            except Failure as failure:
                shown.answered(str(failure))
                raise
            shown.came_to(result)
            return result
        return submit_logged(self._action_executor, run, **arguments)

    def get_or_create_grammar_file(self) -> Path:
        # Rebuilt on every start: a file kept from an older command set lacks the newer commands' words.
        return self.grammar_recognition_restricted_create()

    def grammar_recognition_restricted_create(self) -> Path:
        lang = self.lang
        triggers = wake.words(self.config)
        restricted_add = self.config.get("audio", {}).get("stt", {}).get("restricted-add-line", "") or ""
        rec_str = self.api.manager.construct_recognizer_string()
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
                        self.stt.switch_to_unrestricted()
                        self.config.setdefault("audio", {}).setdefault("stt", {})["speech-mode-restricted"] = False
                        log.info("Switched Vosk STT to unrestricted free speech mode")
                    case "off" if self.api.request_handlers:
                        return Result(random.choice(self.config["answers"]["stt_free_only"]))
                    case "off":
                        # Disable free speech / enable restricted mode
                        grammar_path = self.get_or_create_grammar_file()
                        self.stt.switch_to_restricted(str(grammar_path))
                        self.config.setdefault("audio", {}).setdefault("stt", {})["speech-mode-restricted"] = True
                        log.info(f"Switched Vosk STT to restricted mode with grammar: {grammar_path}")
            else:
                log.info(f"STT backend '{getattr(self.stt, 'backend', 'unknown')}' is already unrestricted")
        else:
            return Result(random.choice(self.config["answers"]["stt_inactive"]))

    def repeat(self, **kwargs):
        for event in reversed(self.api.events.history):
            if event.type != "user_request":
                continue
            prev = event.details["request"]
            matches = self.api.manager.find(prev)
            if any(not cmd.follow_up or cmd.exact for cmd, _ in matches):
                continue
            self.handle(prev)
            return Result("")  # the request repeated answers

    def repeat_answer(self, **kwargs):
        last = self.api.speech.last_spoken
        if last:
            return Result(last)
        fallback = self.config.get("answers", {}).get("nothing_spoken", ["I have not said anything yet, sir."])
        return Result(random.choice(fallback))

    @staticmethod
    def stop(**kwargs):
        os.kill(os.getpid(), signal.SIGKILL)

    def sleep(self, **kwargs):
        self.running = False

    def protocol(self, command, shown=None, **kwargs):
        """Runs the actions listed in the command's `protocol` parameter in order; what they answer is its answer."""
        said = []
        for step in command.parameters["protocol"]:
            action = self.api.find_action(step["action"])
            arguments = {"command": self.api.Command(keywords=command.keywords, action=step["action"],
                                                     parameters=step.get("parameters") or {})}
            if shown is not None and _takes(action, "shown"):
                arguments["shown"] = shown
            result = action(**arguments)
            if isinstance(result, Result):
                if shown is not None:
                    shown.change(**result.view)
                said.append(result.say)
        said = [text for text in said if text is not None]
        return Result(" ".join(filter(None, said))) if said else None
