"""
Hands the requests that the voice commands do not cover to Antigravity (the `agy` CLI), which runs shell
commands to fulfil them and remembers the conversation.

agy runs with its own configuration directory, so nothing of the user's agy setup (MCP servers, hooks, skills,
rules) is loaded: that setup can add many seconds to every request. The agent there consists of prompt.txt and
the run_command tool only.
"""
import json
import logging
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from api import app
from . import models
from utils.constants import USER_STATE_DIR
from utils.log import submit_logged

from . import shown
from .session import Session, SessionError, Stopped

log = logging.getLogger("plugin: antigravity")

HOME = USER_STATE_DIR / "antigravity"
MODELS = "antigravity:models"  # where the list of them is stored
MOST_DONE = 10  # voice commands the agent is told of, the latest ones
LONGEST = 150  # characters of what one of them showed or said
RESTS_AFTER = 300  # seconds after an answer given while Stewart sleeps until agy is ended
MAX_OUTPUT = 20000  # characters of a command's output shown in the desktop app
NOT_FOR_ME = "-"  # the agent's answer to overheard speech, see prompt.txt
# What an answer may begin with, see prompt.txt: how Stewart's face in the desktop app looks along with it
FEELING = re.compile(r"\s*<(calm|warm|delighted|curious|unsure|startled|deflated|docile)>\s*", re.IGNORECASE)
BEGUN_FEELING = re.compile(r"\s*<\w{0,9}")
# What agy puts before a command's output
EXIT_CODE = re.compile(r"Command exited with code (-?\d+)\.\n\n(?:Command output:\n|No output from the command\.)?")
settings = app.config["plugins"]["antigravity"]

_requests = ThreadPoolExecutor(max_workers=1, thread_name_prefix="antigravity")  # one at a time, in order
_lookups = ThreadPoolExecutor(thread_name_prefix="antigravity-shown")
_session = None
_answered = 0.0  # when the last answer ended
_asked = False  # whether it was a question
_listed = False  # whether the models were asked for
_switching = threading.Lock()  # "switch to neon and set the effort to high" are two commands at once
# What a request about the agent's own model has in it
ABOUT_MODEL = re.compile(r"\b(модел|эф+орт|усили|думай|умнее|поумнее|неон|гидроген|хайдро|карбон|опус|сон+ет"
                         r"|model|effort|smarter|think (?:\w+ )?(?:hard|deep|more|less|long|fast|quick)|thinking|reasoning|hydrogen|neon|carbon|opus|sonnet)", re.IGNORECASE)


def _folders() -> str:
    """The names of the folders in the home directory, which are said without their capitals."""
    return ", ".join(sorted(path.name for path in Path.home().iterdir()
                            if not path.name.startswith(".") and path.is_dir()))


def _configure():
    """Writes agy's configuration: the agent, and the permission to run anything but the denied commands."""
    agents = HOME / "config/agents"
    agents.mkdir(parents=True, exist_ok=True)
    prompt = Path(__file__).with_name("prompt.txt").read_text(encoding="utf-8")
    for key, value in {"{home}": str(Path.home()), "{folders}": _folders(), "{desktop}": app.desktop.get_compositor(),
                       "{plugins}": "\n".join(filter(None, (know() for know in app.knowledge_sources)))}.items():
        prompt = prompt.replace(key, value)
    (agents / "stewart.md").write_text(
        "---\nname: stewart\ndescription: Voice assistant\nexcludeDefaultComponents: true\n"
        f"tools: [run_command]\n---\n{prompt}", encoding="utf-8")

    guard = shlex.join([sys.executable, "-S", "-I", str(Path(__file__).with_name("guard.py"))])
    (HOME / "config/hooks.json").write_text(json.dumps({"stewart": {"PreToolUse": [
        {"matcher": "*", "hooks": [{"type": "command", "command": guard, "timeout": 10}]}]
        if "rm" in settings["deny"] else []}}, indent=2))

    cli = HOME / "antigravity-cli"
    cli.mkdir(exist_ok=True)
    (cli / "settings.json").write_text(json.dumps({
        # The default mode, "auto", would run the commands in a sandbox, out of reach of the desktop.
        "agentMode": "accept-edits",
        "enableTerminalSandbox": False,
        "permissions": {"allow": ["command(*)"], "deny": [f"command({command})" for command in settings["deny"]]},
    }, indent=2))


@app.on_start
def start():
    global _session
    if not shutil.which("agy"):
        log.error("The antigravity plugin needs the `agy` command, which was not found")
        return
    _configure()
    _session = Session(_command(settings["model"]), cwd=Path.home())
    _session.conversation = _remembered(app.conversations.current)
    app.events.subscribe(_opened)
    app.events.subscribe(_on_setting)
    app.events.subscribe(_on_microphone)
    # The models listed last time, so that the desktop app has them at once.
    app.events.publish("status", agent=settings["model"], models=app.runtime.read(MODELS, []))
    app.request_handler(take_request)
    if not app.asleep:
        _wake()


def _on_microphone(event):
    """agy, 280 MB, does not run while Stewart sleeps, unless it is asked something in the desktop app."""
    if event.type == "status" and event.details.get("mic") == "listening":
        _wake()
    elif event.type == "status" and event.details.get("mic") == "asleep":
        submit_logged(_requests, _rest)  # after the requests in progress


def _wake():
    global _listed
    submit_logged(_requests, _session.start)
    if not _listed:
        _listed = True
        threading.Thread(target=_list_models, daemon=True, name="antigravity-models").start()


def _rest():
    if app.asleep:
        _session.stop()


def _rest_later():
    """Ends agy, asked something while Stewart sleeps, once nothing more is asked for a while."""
    def rest():
        if time.time() - _answered >= RESTS_AFTER:
            submit_logged(_requests, _rest)
    timer = threading.Timer(RESTS_AFTER, rest)
    timer.daemon = True
    timer.start()


def _command(model) -> list:
    return ["agy", "--gemini_dir", str(HOME), "--agent", "stewart", "--model", model]


def _list_models():
    try:
        listed = subprocess.run(["agy", "models"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                stdin=subprocess.DEVNULL, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning(f"Could not list the models: {e}")
        return
    rows = [line.split("\t") for line in listed.splitlines()]
    models = [{"value": row[0], "title": row[1]} for row in rows if len(row) == 2]
    if models and models != app.runtime.read(MODELS):
        app.runtime.write(MODELS, models)
        app.events.publish("status", models=models)


def _key(chat) -> str:
    """Where the id of the agent's conversation belonging to the conversation `chat` is stored."""
    return f"antigravity:conversation:{chat}"


def _remembered(chat):
    """The id of the agent's conversation belonging to `chat`, or None if there is none or it is forgotten."""
    last = app.runtime.read(_key(chat))
    if last and time.time() - last["time"] > settings["forget-after"] * 3600:
        app.runtime.delete(_key(chat))
        return None
    return last and last["id"]


def _resume(conversation):
    """Continues the agent's `conversation`, or starts a new one if None."""
    global _answered, _asked
    _answered = 0.0
    _asked = False
    _session.stop()
    _session.conversation = conversation
    _session.start()


def _opened(event):
    """A conversation opened on purpose is not forgotten by the agent, however old."""
    if event.type == "chat":
        last = app.runtime.read(_key(event.details["id"]))
        if last:
            app.runtime.write(_key(event.details["id"]), {**last, "time": time.time()})


def _on_setting(event):
    """A changed model or list of forbidden commands applies after the requests in progress; the conversation goes on."""
    if event.type == "setting" and event.details["key"] in ("plugins.antigravity.model", "plugins.antigravity.deny"):
        submit_logged(_requests, _reconfigure)


def _reconfigure():
    _configure()
    _session.command = _command(settings["model"])
    _resume(_session.conversation)
    app.events.publish("status", agent=settings["model"])


def take_request(request, commands, understood, addressed, typed=False) -> bool:
    """Takes what the voice commands do not account for, and the answer to a question the agent asked."""
    in_conversation = time.time() - _answered < settings["follow-up"]
    if not (addressed or in_conversation or settings["without-wake-word"]):
        return False
    actions = {command.action for command in commands}
    if understood and not (_asked and in_conversation or actions & set(settings["take-over"])):
        return False
    if not commands:
        why = "no command found"
    elif not understood:
        why = "not understood"
    elif actions & set(settings["take-over"]):
        why = f"left to the agent: {', '.join(sorted(actions & set(settings['take-over'])))}"
    else:
        why = f"the reply to its question {time.time() - _answered:.0f} s before"
    print(f"→ Antigravity: {request}")
    message = app.trace(route="agent", why=why)
    chat = message["chat"] if message else app.conversations.current
    submit_logged(_requests, _answer, Turn(request, chat, typed, message, time.time()))
    return True


@dataclass
class Turn:
    """A request for the agent, and the conversation it was made in, which stays its own if another is opened."""
    request: str
    chat: str
    typed: bool = False
    message: dict | None = None  # the user's, in which what happened is traced
    taken: float | None = None  # when it was taken over


def _done_meanwhile(chat) -> str:
    """
    What the voice commands did since the agent was last told, so that "put it back" can mean that too:
    "3 min ago какая погода (0°) → Идёт снег, ноль градусов". The format was measured, see ARCHITECTURE.md.
    """
    messages = app.conversations.messages_of(chat)
    told = max((message.get("trace", {}).get("told", 0) for message in messages), default=0)
    done = [message for message in messages if "request" in message and message["time"] > told]
    return f"(Done meanwhile by voice commands: {'; '.join(map(_described, done[-MOST_DONE:]))})\n" if done else ""


def _described(message) -> str:
    """A voice command's message, in short."""
    minutes = int((time.time() - message["time"]) / 60)
    ago = "just now" if minutes < 1 else f"{minutes} min ago" if minutes < 60 else f"{minutes // 60} h ago"
    detail = message["parts"][0].get("detail") or ""
    if detail == message["title"]:  # that of a command without a view of its own
        detail = ""
    detail, answer = (text if len(text) <= LONGEST else text[:LONGEST].rstrip() + "…"
                      for text in (detail, message["answer"]))
    return (f"{ago} {message['request'].strip()}" + (f" ({detail})" if detail else "")
            + (" (failed)" if message["state"] == "error" else "") + (f" → {answer}" if answer else ""))


def _notes(request) -> str:
    """What plugins know that helps with the request; a source that fails is left out."""
    notes = "\n".join(filter(None, map(_note, app.note_sources, [request] * len(app.note_sources))))
    return f"\n[{notes}]" if notes else ""


def _note(source, request) -> str:
    try:
        return source(request)
    except Exception:
        log.exception(f"{source.__qualname__} failed on '{request}'")
        return ""


def _feeling(answer) -> tuple:
    """The feeling an answer begins with, or None, and the answer without it."""
    feeling = FEELING.match(answer)
    return (feeling[1].lower(), answer[feeling.end():]) if feeling else (None, answer)


def _trace(message, **fields):
    """Records in the request's trace what the agent made of it (see app.trace())."""
    if message is not None:
        app.conversations.trace(message, **fields)


class _Progress:
    """
    Shows in the desktop app what the agent is doing in the conversation `chat`: its commands, and its answer while it
    is being written.
    """

    def __init__(self, chat):
        self.chat = chat
        self.commands = {}  # running ones: step index -> message
        self.text = ""
        app.events.publish("status", thinking=True, working=chat)

    def step(self, step):
        if step["step_type"] == "agent_response":
            self.text += step.get("text_delta") or ""
            text = _feeling(self.text)[1]
            if text.strip() != NOT_FOR_ME and not BEGUN_FEELING.fullmatch(text):
                app.events.publish("stream", text=text, chat=self.chat)
        elif step["step_type"] == "tool":
            self.text = ""
            tool, index = step["tool_info"], step.get("step_index")
            if index not in self.commands:
                command = tool["parameters"].get("CommandLine") or json.dumps(tool["parameters"], ensure_ascii=False)
                self.commands[index] = app.conversations.add(
                    "tool", chat=self.chat, name=tool.get("name", "run_command"), title=command, input=command, output="", state="running",
                    parts=shown.views(command))
            if step["state"] == "DONE":
                error = tool.get("error")
                output = (tool.get("output") or "").replace("\r\n", "\n")
                exited = EXIT_CODE.match(output)
                if exited:
                    output = output[exited.end():]
                output = output[-MAX_OUTPUT:]
                if error:
                    output = "\n".join(filter(None, (output, error.get("message"))))
                failed = error or exited and exited[1] != "0"
                message = self.commands.pop(index)
                app.conversations.update(message, state="error" if failed else "done", output=output)
                if not failed:
                    submit_logged(_lookups, shown.complete, message)

    def end(self):
        for message in self.commands.values():
            app.conversations.update(message, state="stopped")
        app.events.publish("stream", text="", chat=self.chat)
        app.events.publish("status", thinking=False, working=None)


def _answer(turn: Turn):
    """Has the agent answer `turn`, in the agent's conversation belonging to the one the request was made in."""
    global _answered, _asked
    _asked = False
    message = turn.message
    progress = _Progress(turn.chat)
    feeling = None
    try:
        wanted = _remembered(turn.chat)
        if _session.conversation != wanted:
            _resume(wanted)
        started = time.time()
        sent = ("(typed) " if turn.typed else "") + _done_meanwhile(turn.chat) + turn.request + _notes(turn.request)
        asked = time.time()
        _trace(message, model=settings["model"], sent=sent, told=started,
               waited=round(started - (turn.taken or started), 2), looked_up=round(asked - started, 2))
        timeout = settings["timeout-typed" if turn.typed else "timeout"]
        feeling, answer = _feeling(_session.ask(sent, timeout, progress.step))
        _trace(message, answered=round(time.time() - asked, 2), silent=answer == NOT_FOR_ME)
        log.info(f"'{turn.request}' answered in {time.time() - started:.1f} s: {answer}")
        app.runtime.write(_key(turn.chat), {"id": _session.conversation, "time": time.time()})
    except Stopped:
        _trace(message, error="stopped")
        return
    except Exception as e:
        if isinstance(e, SessionError):
            log.error(f"No answer to '{turn.request}': {e}")
        else:
            log.exception(f"No answer to '{turn.request}'")
        _trace(message, error=str(e) or repr(e))
        answer = app.locales.translate("antigravity", "failed")
        feeling = "deflated"
    finally:
        progress.end()
    if answer == NOT_FOR_ME:
        return
    _asked = answer.rstrip(' \t\n"\'»)\u201d').endswith("?")
    felt = {"feeling": feeling} if feeling else {}
    if turn.typed:
        app.conversations.add("assistant", chat=turn.chat, text=answer, **felt)
        _ended()
    else:  # the next request does not wait until it was said
        _answered = time.time()
        app.say(answer, cache=False, ended=_ended, chat=turn.chat, **felt)


def _ended():
    """An answer was shown, or said to its end."""
    global _answered
    _answered = time.time()
    if app.asleep:
        _rest_later()


@app.agent_notes
def about_model(request) -> str:
    """How the agent switches its own model, for the requests about that."""
    if not ABOUT_MODEL.search(request):
        return ""
    return (f"You run on {_title(settings['model'])}. Another one, from the next request on: stewart --model NAME LEVEL, "
            "with one of the two or both. NAME may also be smarter or faster, LEVEL higher or lower. "
            f"There are: {models.overview(app.runtime.read(MODELS, []))}")


def _title(value) -> str:
    return next((model["title"] for model in app.runtime.read(MODELS, []) if model["value"] == value), value)


def _spoken(value) -> str:
    """A model as it is said: "Неон, высокое усилие"."""
    name, level = models.parts(_title(value))
    known = next((f"names.{word}" for word in name.lower().split() if app.locales.has("antigravity", f"names.{word}")), None)
    said = app.locales.translate("antigravity", known) if known else name
    return f"{said}, {app.locales.translate('antigravity', f'levels.{level}')}" if level else said


def _switch_model(name=None, level=None):
    with _switching:
        current = settings["model"]
        wanted = models.choose(app.runtime.read(MODELS, []), current, settings["ladder"], name, level)
        if wanted is None:
            return app.Result(app.locales.translate("antigravity", "model.unknown"))
        if wanted["value"] != current:
            app.change_setting(models.KEY, wanted["value"])
            said = "switched"
        else:
            said = {"smarter": "smartest", "faster": "fastest"}.get(name, "same")
    return app.Result(app.locales.translate("antigravity", f"model.{said}", model=_spoken(wanted["value"])),
                      detail=wanted["title"])


@app.action
def agent_model(command, context="", **_):
    return _switch_model(command.parameters["model"], app.lang_utils.find_effort(context))


def _has_effort(command=None, context="", text="", **_) -> bool:
    return bool(command and command.parameters.get("level") or app.lang_utils.find_effort(text or context))


@app.action(accepts=_has_effort)
def agent_effort(command, context="", **_):
    return _switch_model(level=app.lang_utils.find_effort(context) or command.parameters.get("level"))


@app.action
def agent_stop(**_):
    global _asked
    _asked = False
    if _session:
        _session.stop()
        _session.start()


@app.action
def agent_forget(**_):
    if _session:
        app.conversations.new()  # and the next request starts a new conversation of the agent
