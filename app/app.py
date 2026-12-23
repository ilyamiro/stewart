"""The assistant loop: listens or reads text, finds the commands in a request, runs their actions and says the results."""
import concurrent.futures
import functools
import inspect
import logging
import os
import random
import signal
import sys
import threading
import time
from pathlib import Path

from api.commands import filler
from api.shown import Failure, Result, Shown
from app import follow_up, wake
from app.early import EarlyCommands, Ran
from app.patience import Held
from audio.input.loudness import bands
from utils import settings
from utils.constants import DEFAULT_CONFIG_DIR, build, PROJECT_DIR, USER_DATA_DIR
from utils.log import submit_logged
from utils.system import load_yaml

log = logging.getLogger("app")

CHUNK = 1024  # samples read from the microphone at once
SAMPLE_RATE = 16000

# The answers to being called after sleeping less than so many seconds, by their key in the language file.
AWAY = ((600, "default"), (3600, "short_away"), (7200, "under_hour"), (21600, "over_hour"), (43200, "multiple_hours"))


def _back(seconds: float) -> str:
    """The key of the answers to being called after sleeping `seconds`."""
    return next((key for limit, key in AWAY if seconds < limit), "half_day")


def _takes(function, name) -> bool:
    """Whether `function` can be called with the keyword argument `name`."""
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(parameter.kind is parameter.VAR_KEYWORD or parameter.name == name for parameter in parameters)


def _without_lang(arguments: list) -> list:
    """The command line `arguments` without --lang and its value."""
    kept, skip = [], False
    for argument in arguments:
        if skip or argument.startswith("--lang="):
            skip = False
        elif argument in ("-l", "--lang"):
            skip = True
        else:
            kept.append(argument)
    return kept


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
        self._deaf = False  # whether the microphone heard Stewart itself at the last look
        self._last_command = None  # (Command, monotonic timestamp) for short follow-ups
        self.wake = wake.Wake(self.config, self._understood)
        self.last_time = time.time()  # of the last request or answer
        self._slept = None  # for how many seconds, until the request it was woken with is handled
        self._thinking = False  # whether an agent works on a request
        self._waiting = False  # whether that was said, so that its answer may be answered
        self._restart = None  # how to restart once the request in progress is done, see restart()

    def start(self):
        """Loads plugins and the command set; call once before listen() or type_in()."""
        self.api.load_plugins()
        self.api.add_commands("core", load_yaml(str(DEFAULT_CONFIG_DIR / "commands.yaml")), self.config.get("commands"))
        for builtin in (self.protocol, self.stop, self.repeat, self.repeat_answer, self.grammar_restrict, self.sleep,
                        self.switch_language, self.speak_aloud):
            self.api.action(builtin)
        self.api.events.subscribe(self._on_event)
        build()  # found out now rather than during the first request
        for hook in self.api.start_hooks:
            hook()

    def _on_event(self, event):
        if event.type == "setting" and event.details["key"] == "settings.trigger.trigger-mode":
            self.wake.reset()
        elif event.type == "message" and event.details["message"]["type"] == "assistant":
            self.last_time = time.time()  # the user may answer
        elif event.type == "status" and "thinking" in event.details:
            self._thinking = event.details["thinking"]
            self._waiting = self._waiting and self._thinking

    def type_in(self):
        """Takes requests typed in the terminal, until it is closed, "exit" is typed or Stewart is told to sleep."""
        self.running = True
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
                    from utils.settings import set_lang
                    try:
                        target = set_lang(new_lang)
                    except (ValueError, OSError) as e:
                        print(f"The language cannot be '{new_lang}': {e}")
                        continue
                    print(f"Default language set to '{new_lang}' in {target}. Please restart Stewart to apply.")
                    continue
                _, request = self.wake.remove(user_input)
                self.handle(user_input if request == "blank" else request)
        except EOFError:
            self.running = False
            if not sys.stdin.isatty():  # started by the desktop app, which goes on sending requests
                threading.Event().wait()
        except KeyboardInterrupt:
            self.running = False

    def listen(self, stt):
        """
        Listens to the microphone for good: to requests, until it falls asleep (`inactivity-threshold` seconds without
        one, or "sleep"), then until it is called. It begins asleep if `api.asleep`.
        """
        self._prepare(stt)
        said = ""
        if self.api.asleep:
            said = self.wait_for_wake()
        else:
            stt.wake()
        while True:
            self.running = True
            self.last_time = time.time()
            if not said:
                self.stt.flush()
            self.listen_until_asleep(said)
            said = self.wait_for_wake()

    def _prepare(self, stt):
        """Makes `stt` the microphone, with the grammar and the words of the commands."""
        self.stt = stt
        stt_config = self.config.setdefault("audio", {}).setdefault("stt", {})
        if stt_config.get("speech-mode-restricted", False) and self.api.request_handlers:
            stt_config["speech-mode-restricted"] = False
            self.stt.switch_to_unrestricted()
        if stt_config.get("speech-mode-restricted", False) and getattr(self.stt, "backend", "vosk") == "vosk":
            grammar_path = self.write_grammar_file()
            self.stt.switch_to_restricted(str(grammar_path))
            log.info(f"Initialized Vosk STT in restricted grammar mode from: {grammar_path}")
        self.stt.set_command_vocabulary(self.api.manager, triggers=wake.words(self.config))

    def _show_voice(self, audio, speaking):
        """Shows in the desktop app how loud the user speaks, and once that they have stopped."""
        if speaking or self._voice_shown:
            self.api.events.publish("voice", bands=bands(audio) if speaking else [])
        self._voice_shown = speaking

    def _is_idle(self) -> bool:
        """Whether `inactivity-threshold` seconds have passed since the last request and answer, and none is awaited."""
        return (time.time() - self.last_time > self.config["settings"]["inactivity-threshold"]
                and not (self._thinking and self._waiting))

    def _read_microphone(self) -> bytes:
        """
        The next CHUNK of the microphone, but silence while it hears Stewart itself: what the user had said before that
        ends there, and is handled.
        """
        audio = self.stt.stream.read(CHUNK, exception_on_overflow=False)
        was_deaf, self._deaf = self._deaf, self.api.deaf
        if was_deaf and not self._deaf:
            self.stt.drain()
        return bytes(len(audio)) if was_deaf or self._deaf else audio

    def listen_until_asleep(self, said=""):
        """Hears and handles requests until it _is_idle(), or "sleep". `said`: what it was woken with, perhaps not all yet."""
        early = self._early_execution_enabled()
        api = self.api
        stt = self.stt
        stt_listen = stt.listen
        stt_partial = getattr(stt, "partial", None)
        early_cmds = self.early
        held = Held(self)
        if said:
            held.add(said)
        shown_partial = ""
        api.events.publish("status", mic="listening")
        try:
            while self.running:
                if not held.text and not stt.hearing and self._is_idle():
                    self.running = False
                if api.is_speaking:
                    self.last_time = time.time()
                audio = self._read_microphone()
                for text in stt_listen(audio):
                    held.add(text)
                self._show_voice(audio, stt.hearing)
                words = stt_partial() if stt_partial is not None else None
                # Whisper on a processor has no partial transcripts; it hears speech, not any sound.
                if held.is_over(CHUNK / SAMPLE_RATE, stt.transcribing or (stt.hearing if words is None else words),
                                stt.hearing):
                    self.heard(held.take(), early=early_cmds.take())
                    early_cmds.finish()
                    partial = ""
                else:
                    partial = f"{held.text} {words or ''}".strip()
                    if early:
                        early_cmds.update(partial)
                if partial != shown_partial:
                    shown_partial = partial
                    api.events.publish("partial", text=partial)
        finally:
            self._show_voice(b"", False)
            early_cmds.finish()

    def wait_for_wake(self) -> str:
        """
        Sleeps: listens for the wake word only, whatever the `trigger-mode`, until it is said, and returns what was said
        with it. The user may still be talking: the microphone goes on where that ended.
        """
        asleep = time.time()
        stt = self.stt
        stt.rest(self.wake.called)
        self.api.sleep()
        stt.flush()
        while True:
            audio = self._read_microphone()
            said = next((text for text in stt.listen(audio) if self.wake.called(text)), None)
            if said is not None:
                self._slept = time.time() - asleep
                stt.wake()
                self.api.wake()
                return said

    def _early_execution_enabled(self) -> bool:
        """Running commands before the utterance ends needs partial transcripts, which Whisper has not, and no
        speaker check (only Vosk's final transcript carries the speaker)."""
        return (self.config["settings"].get("early-execution", True)
                and getattr(self.stt, "backend", None) in ("vosk", "gigaam", "parakeet")
                and hasattr(self.stt, "partial")
                and not self.config.get("audio", {}).get("stt", {}).get("speaker-recognition"))

    def handle(self, request, early=None, addressed=True, typed=False, via=None):
        """
        Runs the commands in `request`, unless a request handler takes it over; `early` lists those of it already run
        (app.early.Ran, or (command, context) pairs), `addressed` tells whether the user was certainly talking to the
        assistant, `typed` whether the request was written in the desktop app, and `via` "phone" if it came from the
        phone app. The actions run one after another, in the order said, and what they came to is said once they ended.
        """
        early = [Ran(*ran) for ran in early or []]
        if not request and not early:
            if self.wake.mode != "disabled":
                self.api.acknowledge()
            return
        raw_request = request
        request = self._in_right_layout(raw_request)
        if not typed and not early:
            request = self._with_follow_up(request)

        self.api.events.record(self.api.Event(
            "user_request",
            {"request": request}
        ))
        initial_trace = {"build": build()}
        if request.strip() != raw_request.strip():
            initial_trace["read_as"] = request.strip()
        message = self.api.conversations.add("user", text=raw_request.strip(), trace=initial_trace,
                                             **({"via": via} if via else {}))
        self.api.handling(message)
        runs = self._show_early_runs(early)  # (command, Shown, future of its action) in the order said

        parsed = self._parse(request, early)
        self.api.trace(commands=[" ".join(match.command.keywords) for match, _ in parsed.matches],
                       unaccounted=parsed.unaccounted)
        if self._taken_over(request, parsed, addressed, typed):
            self._last_command = None
            if addressed or typed:  # what was overheard may be for nobody here: only its answer keeps Stewart awake
                self.last_time = time.time()
            self._waiting = not typed
            self.api.events.trim(self.config["settings"]["max-history-length"])
            return

        remaining = parsed.commands  # (command, context, the part it was said in), but those run early
        commands = [[ran.command, ran.context] for ran in early] + remaining
        self.api.trace(route="commands" if commands else "nothing",
                       **({} if commands else {"why": "no command found" + ("" if addressed else ", and no wake word")}))

        if commands:
            self.last_time = time.time()
            last_command = commands[-1][0]
            if not last_command.exact and not last_command.continues and last_command.follow_up:
                self._last_command = (last_command, time.monotonic())
            self._run_commands(remaining, runs)

        elif self.config["settings"]["react-no-command"]:
            self._last_command = None
            self.api.acknowledge()
        else:
            self._last_command = None
            self.api.conversations.add("unmatched")

        self.api.events.trim(self.config["settings"]["max-history-length"])

    def _show_early_runs(self, early) -> list:
        """Shows the commands that ran before the utterance ended; returns them as (command, Shown, future)."""
        runs = []
        for ran in early:
            shown = ran.shown or Shown(self.api.conversations, ran.command)
            message = shown.add("running")
            future = ran.future if ran.shown else self._ended()
            self._show_result(message, future)
            runs.append((ran.command, shown, future))
        return runs

    def _run_commands(self, remaining, runs):
        """Starts the actions of `remaining` (command, context, said) one after another, and says what they came to."""
        last = next((future for _, _, future in reversed(runs) if future is not None), None)
        for command, context, said in remaining:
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

    def _with_follow_up(self, request: str) -> str:
        """Resolves short follow-ups to the previous voice command ("и телеграм", "same for browser", "ещё на 10")."""
        if not self._last_command or self._understood(request):
            return request
        last_command, said_at = self._last_command
        if time.monotonic() - said_at > follow_up.WINDOW:
            return request
        return follow_up.resolve(request, last_command, self.api.manager, self.api.lang_utils.is_quantity,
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
        """Whether the commands found in `request` account for all of it."""
        return self._parse(request).understood

    def _parse(self, request, early=()):
        """What Manager.parse() finds in `request`, without the wake words and the commands run early (app.early.Ran)."""
        return self.api.manager.parse(request, self.api.lang_utils.is_quantity, wake.heard(wake.words(self.config)),
                                      [(ran.command, ran.context) for ran in early])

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
            self.api.say(answer)
        if self._restart is not None:
            self.restart(**self._restart)

    def _show_result(self, message, future):
        """Shows how the action started by do() ended."""
        if future is None:
            self.api.conversations.update(message, state="error", output="There is no such action")
            return

        def finished(future):
            error = future.exception()
            self.api.conversations.update(message, state="error" if error else "done", output=str(error or ""))
        future.add_done_callback(finished)

    def _taken_over(self, request, parsed, addressed, typed) -> bool:
        """
        Offers the request, without the wake word and the commands run early, to the request handlers; not one they
        understand with a command that is never taken over (stop, sleep).
        """
        commands = [command for command, _, _ in parsed.commands]
        if (not self.api.request_handlers or not parsed.rest
                or parsed.understood and not all(command.taken_over for command in commands)):
            return False
        rest = request if typed else " ".join(t.text for t in parsed.rest)
        return any(handler(rest, commands=commands, understood=parsed.understood, addressed=addressed, typed=typed)
                   for handler in self.api.request_handlers)

    def heard(self, text, early=None):
        """Handles an utterance the microphone heard, if it was said to Stewart; `early`: see handle()."""
        found = self.wake.heard(text)
        slept, self._slept = self._slept, None
        if found:
            request, addressed = found
            if slept is not None and not early and self.wake.remove(text)[1] == "":  # called, and nothing else
                self.api.say(random.choice(self.config["answers"][_back(slept)]))
                return
            self.handle(request, early, addressed=addressed)

    def do(self, command, request="", shown=None, after=None):
        """
        Runs the action of a matched (command, context) pair in the action thread pool, once the future `after`, that of
        the action said before it, is done. An action without a context gets `request`, the words the command was said
        in ("ten percent louder"). Returns its future, whose result is what the action returned, or None if there is no
        such action. `shown` is how the desktop app shows it: the action is given it too if it takes `shown`, and what
        it returns is added to it.
        """
        matched = command[0]
        context = command[1] if (len(command) > 1 and command[1]) else request
        action = self.api.find_action(matched.action_key)
        if not action:
            log.warning(f"Action '{matched.action}' not found")
            return None
        shown = shown or Shown(self.api.conversations, matched, request)
        arguments = {"command": matched, "context": context}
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

    def write_grammar_file(self) -> Path:
        """Writes Vosk's restricted grammar, anew every time: a file kept from an older command set lacks the newer words."""
        lang = self.lang
        triggers = wake.words(self.config)
        restricted_add = self.config.get("audio", {}).get("stt", {}).get("restricted-add-line", "") or ""
        command_words = self.api.manager.construct_recognizer_string()
        content = '["' + " ".join(triggers) + ((" " + restricted_add.strip()) if restricted_add.strip() else "") + ((" " + command_words.strip()) if command_words.strip() else "") + '"]'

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
        """The voice command that switches Vosk between its restricted grammar and free speech."""
        if self.config.get("settings", {}).get("text-mode", False):
            return Result(random.choice(self.config["answers"]["stt_inactive"]))
        if getattr(self.stt, "backend", "vosk") != "vosk":
            log.info(f"STT backend '{getattr(self.stt, 'backend', 'unknown')}' is already unrestricted")
            return
        command = kwargs.get("command")
        way = command.parameters.get("way", "on") if command and hasattr(command, "parameters") and isinstance(command.parameters, dict) else "on"
        stt_config = self.config.setdefault("audio", {}).setdefault("stt", {})
        match way:
            case "on":
                self.stt.switch_to_unrestricted()
                stt_config["speech-mode-restricted"] = False
                log.info("Switched Vosk STT to unrestricted free speech mode")
            case "off" if self.api.request_handlers:
                return Result(random.choice(self.config["answers"]["stt_free_only"]))
            case "off":
                grammar_path = self.write_grammar_file()
                self.stt.switch_to_restricted(str(grammar_path))
                stt_config["speech-mode-restricted"] = True
                log.info(f"Switched Vosk STT to restricted mode with grammar: {grammar_path}")

    def repeat(self, **kwargs):
        """The voice command that handles the last request again."""
        for event in reversed(self.api.events.history):
            if event.type != "user_request":
                continue
            previous_request = event.details["request"]
            matches = self.api.manager.find(previous_request)
            if any(not command.follow_up or command.exact for command, _ in matches):
                continue
            self.handle(previous_request)
            return Result("")  # the request repeated answers

    def repeat_answer(self, **kwargs):
        """The voice command that says the last answer again."""
        last = self.api.speech.last_spoken
        if last:
            return Result(last)
        fallback = self.config.get("answers", {}).get("nothing_spoken", ["I have not said anything yet, sir."])
        return Result(random.choice(fallback))

    def stop(self, command, context="", **kwargs):
        if self.wake.called(context):
            context = self.wake.remove(context)[1]
        words = {token.clean for token in self.api.manager.tokenize(context)}
        words -= {*command.keywords, *sum(command.synonyms.values(), [])}
        if not all(map(filler, words)):  # "stop the washing machine" is not about Stewart
            return Result(random.choice(self.config["answers"]["default"]))
        self.quit()

    @staticmethod
    def quit():
        """Ends Stewart at once, for good: "stop", and the button of the desktop app."""
        os.kill(os.getpid(), signal.SIGKILL)

    def sleep(self, **kwargs):
        """The voice command that makes Stewart stop listening until it is called."""
        self.running = False

    def switch_language(self, command, **kwargs):
        """The voice command that restarts Stewart in another language: `language` of its parameters, or the other one."""
        language = command.parameters.get("language") or ("en" if self.lang == "ru" else "ru")
        if language == self.lang:
            return Result(random.choice(self.config["answers"]["language"]))
        settings.set_lang(language)
        self._restart = {"language": True}
        return Result("")

    def restart(self, language=False):
        """
        Starts Stewart again in place of this process, with the conversation that is open, and awake if it is awake.
        With `language` it is for another language, which it says, also over the one it was started with.
        """
        os.environ["STEWART_CHAT"] = self.api.conversations.current
        arguments = sys.orig_argv[1:]
        if language:
            os.environ.pop("STEWART_LANG", None)
            arguments = _without_lang(arguments)
        if language or not self.api.asleep:
            os.environ["STEWART_AWAKE"] = "language" if language else "restarted"
        os.execv(sys.executable, [sys.executable, *arguments])

    def speak_aloud(self, command, **kwargs):
        """The voice command for the silent mode, in which answers are only shown and the voice is not loaded."""
        self.api.change_setting("audio.tts.enable", command.parameters["way"] == "on")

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
