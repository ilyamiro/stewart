import concurrent.futures
import functools
import logging
import os
import random
import signal
import threading
import time
from pathlib import Path

from api.commands import filler
from api.shown import Shown
from app.early import EarlyCommands, Ran
from app.patience import Held
from audio.input.corrector import fast_damerau_levenshtein
from audio.input.loudness import bands
from utils.constants import BUILD, DEFAULT_CONFIG_DIR, PROJECT_DIR, USER_DATA_DIR
from utils.log import submit_logged
from utils.system import load_yaml

log = logging.getLogger("app")

CHUNK = 1024  # samples read from the microphone at once
SAMPLE_RATE = 16000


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

            triggers = self.config.get("settings", {}).get("trigger", {}).get("triggers", ["stewart"])
            self.stt.set_command_vocabulary(self.api.manager, triggers=triggers)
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
        tokens, matches = manager.match(request)
        self.api.trace(commands=[" ".join(match.command.keywords) for match, _ in matches],
                       unaccounted=manager.unaccounted(self._without_wake_words(tokens), matches,
                                                       self.api.lang_utils.is_quantity))
        if self._taken_over(request, tokens, matches, early, addressed, typed):
            self._last_command = None
            self.last_time = time.time()
            self.api.events.trim(self.config["settings"]["max-history-length"])
            return

        remaining = []  # (command, context, the part of the request it was said in)
        for i, (match, context) in enumerate(matches):
            next_start = matches[i + 1][0].start if i + 1 < len(matches) else len(tokens)
            if i == 0:
                start = 0
            else:
                split = manager._split_between(tokens, matches[i - 1][0].end, match.start)
                start = split + 1 if split < match.start else match.start
            end = manager._split_between(tokens, match.end, next_start) if i + 1 < len(matches) else next_start
            said = manager.said(request, tokens, start, end)
            remaining.append((match.command, context, said))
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
            if (not last_cmd.exact and not last_cmd.continues
                    and last_cmd.action not in ("repeat", "repeat_answer", "stop", "sleep")):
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

    _FOLLOW_UP_WINDOW = 25.0
    _SAME_CUES = (
        ("то", "же", "самое"), ("тоже", "самое"), ("and", "the", "same"), ("the", "same"),
        ("а", "ещё"), ("а", "еще"), ("и",), ("ещё",), ("еще",),
        ("также",), ("тоже",), ("and",), ("also",), ("same",),
    )
    _MORE_WORDS = {"ещё", "еще", "опять", "more", "again"}
    _REPEATABLE_ACTIONS = {"volume", "brightness", "media_control", "switch_workspace"}

    def _with_follow_up(self, request: str) -> str:
        """Resolves short follow-ups to the previous voice command ("и телеграм", "same for browser", "ещё на 10")."""
        if not self._last_command or self._understood(request):
            return request
        last_cmd, when = self._last_command
        if time.monotonic() - when > self._FOLLOW_UP_WINDOW:
            return request

        tokens = self._without_wake_words(self.api.manager._tokenize(request))
        if not tokens:
            return request
        words = [t.clean for t in tokens]

        # 1. "ещё" / "ещё на 10" / "a bit more" after relative adjustments (volume/brightness/track/workspace).
        if (last_cmd.action in self._REPEATABLE_ACTIONS and last_cmd.parameters.get("command") != "set"
                and any(w in self._MORE_WORDS for w in words)):
            is_qty = self.api.lang_utils.is_quantity
            qty_kind = last_cmd.quantity if isinstance(last_cmd.quantity, str) else None
            if all(w in self._MORE_WORDS or filler(w) or (last_cmd.quantity and is_qty(w, qty_kind)) for w in words):
                extras = [t.text for t in tokens if t.clean not in self._MORE_WORDS]
                base = " ".join(last_cmd.keywords)
                return f"{base} {' '.join(extras)}".strip() if extras else base

        # 2. "и телеграм" / "то же самое для браузера" / "and the same for telegram".
        if len(last_cmd.keywords) >= 2:
            for cue in self._SAME_CUES:
                clen = len(cue)
                if len(words) > clen and tuple(words[:clen]) == cue:
                    rest = tokens[clen:]
                    while rest and (rest[0].clean in ("для", "с", "for", "with") or filler(rest[0].clean)):
                        rest = rest[1:]
                    if not rest:
                        continue
                    rewritten = f"{last_cmd.keywords[0]} {' '.join(t.text for t in rest)}"
                    r_tokens, r_matches = self.api.manager.match(rewritten)
                    if (r_matches and not any(m.command.exact for m, _ in r_matches)
                            and self.api.manager.understood(r_tokens, r_matches, self.api.lang_utils.is_quantity)):
                        return rewritten
        return request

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

    _STANDARD_TRIGGERS = ("стюарт", "стюард", "stewart", "steward", "stuart", "stewert")
    _EDGE_PUNCT = ",.!?;:—–-()[]{}\"'`~*"

    def _all_triggers(self) -> list:
        configured = self.config.get("settings", {}).get("trigger", {}).get("triggers") or []
        triggers = []
        for trigger in (*configured, *self._STANDARD_TRIGGERS):
            clean = trigger.strip().lower()
            if clean and clean not in triggers:
                triggers.append(clean)
        return triggers

    def _without_wake_words(self, tokens) -> list:
        wake_words = {word for trigger in self._all_triggers() for word in trigger.split()}
        return [t for t in tokens if t.clean not in wake_words]

    @staticmethod
    def _ended():
        """A future already done, of an action that ran without one (in tests)."""
        future = concurrent.futures.Future()
        future.set_result(None)
        return future

    def _confirm(self, runs):
        """
        Says what the commands of a request came to, once their actions have ended: that one failed, or the command's
        fixed response, unless an action said something itself or speaks for its command (`tts`).
        """
        if any(future is None or future.exception() and not shown.answer for _, shown, future in runs):
            answer = random.choice(self.config["answers"]["failed"])
        elif any(command.tts or shown.answer for command, shown, _ in runs):
            return
        elif len(runs) == 1 and runs[0][0].responses:
            answer = random.choice(runs[0][0].responses)
        else:
            answer = random.choice(self.config["answers"]["multi"])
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

    @classmethod
    def _clean_after_trigger(cls, tokens: list) -> str:
        text = " ".join(tokens).strip().lstrip(cls._EDGE_PUNCT).rstrip(",;:—–-").strip()
        return text if any(ch.isalnum() for ch in text) else ""

    def remove_trigger_word(self, request):
        req_clean = request.strip().lower()
        if not req_clean:
            return "blank", "blank"

        tokens = req_clean.split()
        if not tokens:
            return "blank", "blank"

        while len(tokens) > 1 and filler(tokens[0].strip(self._EDGE_PUNCT)):  # "э, привет, Стюарт, ..."
            if self._understood(tokens[0]):  # "стоп, Стюарт": an interjection, but a command too
                break
            tokens = tokens[1:]

        if (len(tokens) >= 2 and tokens[0].strip(self._EDGE_PUNCT) == "stew"
                and tokens[1].strip(self._EDGE_PUNCT) in ("art", "ward", "ert")):
            tokens = ["stewart"] + tokens[2:]

        clean_tokens = [tok.strip(self._EDGE_PUNCT) for tok in tokens]
        all_triggers = self._all_triggers()

        # Check multi-word and single-word triggers on whole tokens (no substring hits inside words).
        for trigger in all_triggers:
            trig_words = trigger.split()
            tlen = len(trig_words)
            if tlen <= len(clean_tokens) and clean_tokens[:tlen] == trig_words:
                return trigger, self._clean_after_trigger(tokens[tlen:])

        for trigger in all_triggers:
            trig_words = trigger.split()
            tlen = len(trig_words)
            for i in range(1, len(clean_tokens) - tlen + 1):
                if clean_tokens[i:i + tlen] == trig_words:
                    after = self._clean_after_trigger(tokens[i + tlen:])
                    if after:
                        return trigger, after
                    return trigger, self._clean_after_trigger(tokens[:i])

        first = clean_tokens[0]
        if first:
            for trigger in all_triggers:
                if " " in trigger:
                    continue
                if abs(len(first) - len(trigger)) <= 2:
                    d = fast_damerau_levenshtein(first, trigger, max_dist=2)
                    if d <= 1 or (len(trigger) >= 6 and d <= 2):
                        return trigger, self._clean_after_trigger(tokens[1:])

        return "blank", "blank"

    def trigger_counter(self, times):
        trigger_word_countdown_thread = threading.Timer(times, self.trigger_change)
        trigger_word_countdown_thread.start()

    def trigger_change(self):
        self.trigger_timed_needed = True

    def do(self, command, request="", shown=None, after=None):
        """
        Runs the action of a matched (command, context) pair in the action thread pool, once the future `after`, that of
        the action said before it, is done. An action without a context gets `request`, the words the command was said
        in ("ten percent louder"). Returns its future, or None if there is no such action. `shown` is how the desktop
        app shows it.
        """
        cmd_obj = command[0]
        ctx = command[1] if (len(command) > 1 and command[1]) else request
        action = self.api.actions.get(cmd_obj.action)
        if not action:
            log.warning(f"Action '{cmd_obj.action}' not found")
            return None
        run = (shown or Shown(self.api.conversations, cmd_obj, request)).shown_by(action)
        if after is not None:
            run = self._after(after, run)
        return submit_logged(self._action_executor, run, command=cmd_obj, context=ctx, history=self.api.events.history)

    @staticmethod
    def _after(future, action):
        @functools.wraps(action)
        def run(**arguments):
            concurrent.futures.wait([future])
            return action(**arguments)
        return run

    def get_or_create_grammar_file(self) -> Path:
        # Rebuilt on every start: a file kept from an older command set lacks the newer commands' words.
        return self.grammar_recognition_restricted_create()

    def grammar_recognition_restricted_create(self) -> Path:
        lang = self.lang
        triggers = self.config.get("settings", {}).get("trigger", {}).get("triggers") or ["stewart", "стюарт"]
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
                        self.api.say(random.choice(self.config["answers"]["stt_free_only"]))
                    case "off":
                        # Disable free speech / enable restricted mode
                        grammar_path = self.get_or_create_grammar_file()
                        self.stt.switch_to_restricted(str(grammar_path))
                        self.config.setdefault("audio", {}).setdefault("stt", {})["speech-mode-restricted"] = True
                        log.info(f"Switched Vosk STT to restricted mode with grammar: {grammar_path}")
                        if cmd.responses:
                            self.api.say(random.choice(cmd.responses))
            else:
                log.info(f"STT backend '{getattr(self.stt, 'backend', 'unknown')}' is already unrestricted")
        else:
            self.api.say(random.choice(self.config["answers"]["stt_inactive"]))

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
            self.stt.switch_to_restricted(str(grammar_path))
        return added

    def repeat(self, **kwargs):
        for event in reversed(self.api.events.history):
            if event.type != "user_request":
                continue
            prev = event.details["request"]
            matches = self.api.manager.find(prev)
            if any(cmd.action in ("repeat", "repeat_answer") or cmd.exact for cmd, _ in matches):
                continue
            self.handle(prev)
            return

    def repeat_answer(self, **kwargs):
        last = self.api.speech.last_spoken
        if last:
            self.api.say(last)
        else:
            fallback = self.config.get("answers", {}).get("nothing_spoken", ["I have not said anything yet, sir."])
            self.api.say(random.choice(fallback))

    @staticmethod
    def stop(**kwargs):
        os.kill(os.getpid(), signal.SIGKILL)

    def sleep(self, **kwargs):
        self.running = False

    def protocol(self, command, **kwargs):
        """Runs the actions listed in the command's `protocol` parameter in order."""
        for step in command.parameters["protocol"]:
            self.api.actions[step["action"]](command=self.api.Command(
                keywords=command.keywords,
                action=step["action"],
                parameters=step.get("parameters") or {}
            ))
