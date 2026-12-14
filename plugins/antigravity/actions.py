"""
Hands the requests that the voice commands do not cover to Antigravity (the `agy` CLI), which runs shell
commands to fulfil them and remembers the conversation.

agy runs with its own configuration directory, so nothing of the user's agy setup (MCP servers, hooks, skills,
rules) is loaded: that setup can add many seconds to every request. The agent there consists of prompt.txt and
the run_command tool only.
"""
import json
import logging
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from api import app
from utils.constants import USER_STATE_DIR

from .session import Session, SessionError, Stopped

log = logging.getLogger("plugin: antigravity")

HOME = USER_STATE_DIR / "antigravity"
NOT_FOR_ME = "-"  # the agent's answer to overheard speech, see prompt.txt
settings = app.config["plugins"]["antigravity"]

_requests = ThreadPoolExecutor(max_workers=1, thread_name_prefix="antigravity")  # one at a time, in order
_session = None
_answered = 0.0  # when the last answer ended
_asked = False  # whether it was a question
_told = time.time()  # commands run since then are unknown to the agent


def _programs() -> str:
    """The programs the voice commands start: "открой телеграм: Telegram"."""
    programs = {}
    for command in app.manager.commands:
        if command.action == "launch_app":
            programs.setdefault(" ".join(command.parameters["command"]), " ".join(command.keywords))
    return "\n".join(f"{said}: {program}" for program, said in programs.items())


def _configure():
    """Writes agy's configuration: the agent, and the permission to run anything but the denied commands."""
    agents = HOME / "config/agents"
    agents.mkdir(parents=True, exist_ok=True)
    prompt = Path(__file__).with_name("prompt.txt").read_text(encoding="utf-8")
    for key, value in {"{home}": str(Path.home()), "{desktop}": app.desktop.get_compositor(),
                       "{programs}": _programs()}.items():
        prompt = prompt.replace(key, value)
    (agents / "stewart.md").write_text(
        "---\nname: stewart\ndescription: Voice assistant\nexcludeDefaultComponents: true\n"
        f"tools: [run_command]\n---\n{prompt}", encoding="utf-8")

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
    _session = Session(["agy", "--gemini_dir", str(HOME), "--agent", "stewart", "--model", settings["model"]],
                       cwd=Path.home())
    last = app.runtime.read("antigravity:conversation")
    if last and time.time() - last["time"] < settings["forget-after"] * 3600:
        _session.conversation = last["id"]
    _session.start()
    app.request_handler(take_request)


def take_request(request, commands, understood, addressed) -> bool:
    """Takes what the voice commands do not account for, and the answer to a question the agent asked."""
    in_conversation = time.time() - _answered < settings["follow-up"]
    if not addressed and not in_conversation:
        return False
    actions = {command.action for command in commands}
    if understood and (actions & {"agent_stop", "agent_forget"}
                       or not (_asked and in_conversation or actions & set(settings["take-over"]))):
        return False
    print(f"→ Antigravity: {request}")
    _requests.submit(_answer, request)
    return True


def _since_last_request() -> str:
    """What the voice commands did meanwhile, so that "put it back" can mean that too."""
    global _told
    done = [e.details["user_request"] for e in app.events.history if e.type == "command_detected" and e.timestamp > _told]
    _told = time.time()
    return f"(Done meanwhile by voice commands: {'; '.join(done)})\n" if done else ""


def _answer(request):
    global _answered, _asked
    last = app.runtime.read("antigravity:conversation")
    if last and time.time() - last["time"] > settings["forget-after"] * 3600 and _session.conversation == last["id"]:
        agent_forget()
    try:
        started = time.perf_counter()
        answer = _session.ask(_since_last_request() + request, settings["timeout"])
        log.info(f"'{request}' answered in {time.perf_counter() - started:.1f} s: {answer}")
        app.runtime.write("antigravity:conversation", {"id": _session.conversation, "time": time.time()})
    except Stopped:
        return
    except SessionError as e:
        log.error(f"No answer to '{request}': {e}")
        answer = app.locales.translate("antigravity", "failed")
    if answer == NOT_FOR_ME:
        return
    print(f'Stewart: "{answer}"')
    _asked = answer.endswith("?")
    app.say_sync(answer, cache=False)
    _answered = time.time()


@app.action
def agent_stop(**_):
    if _session:
        _session.stop()
        _session.start()


@app.action
def agent_forget(**_):
    if _session:
        _session.stop()
        _session.conversation = None
        app.runtime.delete("antigravity:conversation")
        _session.start()
