"""
What Stewart, as it is in this repository and with the user's settings, would do with a request. Nothing is run or said,
and it runs sealed off from this computer (see the script `sealed`).

  nix-shell --run "python .agents/skills/stewart-analyze/scripts/try.py 'открой файлы' 'что у меня с почтой'"

For a request that goes to the agent, what it would be told along with it is printed. With --agent the agent really gets
the requests, as one conversation; it may run only the commands that begin with an --allow, and a refused one shows what
it wanted to do. Allow only what reads, with its subcommand: the network is not sealed off, and "life studieplus" would
include sending messages.

  try.py --agent --allow 'life studieplus get-schedule' 'что задали по истории'
"""
import argparse
import atexit
import json
import os
import shutil
import sys
import tempfile
import time
from concurrent.futures import Future
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path[0] = str(ROOT)  # in place of this directory

import yaml

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("requests", nargs="+")
parser.add_argument("--agent", action="store_true")
parser.add_argument("--allow", action="append", default=[], metavar="COMMAND")
options = parser.parse_args()

if "STEWART_SEALED" not in os.environ:
    sealed = str(Path(__file__).with_name("sealed"))
    os.execv(sealed, [sealed, sys.executable, *sys.argv])

# A copy of the user's configuration without speech, and empty state, so that nothing of theirs is touched.
temporary = Path(tempfile.mkdtemp(prefix="stewart-try-"))
atexit.register(shutil.rmtree, temporary, ignore_errors=True)
config = Path(os.environ.get("STEWART_CONFIG_DIR")
              or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "stewart")
if config.is_dir():
    shutil.copytree(config, temporary / "config")
(temporary / "config").mkdir(exist_ok=True)
settings_file = temporary / "config/config.yaml"
settings = (yaml.safe_load(settings_file.read_text(encoding="utf-8")) if settings_file.exists() else None) or {}
settings.setdefault("audio", {}).setdefault("tts", {})["enable"] = False
settings.setdefault("settings", {})["animation"] = False
settings_file.write_text(yaml.safe_dump(settings, allow_unicode=True), encoding="utf-8")
data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
os.environ.setdefault("STEWART_DATA_DIR", str(Path(data) / "stewart"))  # with the user's own plugins
os.environ.update(STEWART_CONFIG_DIR=str(temporary / "config"), STEWART_CACHE_DIR=str(temporary / "cache"),
                  STEWART_STATE_DIR=str(temporary / "state"))
os.environ.pop("STEWART_CHAT", None)

home = os.environ["HOME"]
os.environ["HOME"] = str(temporary)  # nothing of the user's home: ~/.stewart/config.yaml, the store's old ~/.cache file
from api import app as api

os.environ["HOME"] = home
import app.app
from app import App

app.app.print = lambda *args, **kwargs: None  # it reports commands as run and answers as said


def finished():
    """A future already done, for what the dispatcher waits on."""
    future = Future()
    future.set_result(None)
    return future


class Trial(App):
    def do(self, command, request="", shown=None, after=None):
        command, context = command[0], command[1] or request
        print(f"  → command {command.action}({command.parameters or ''}), known as '{' '.join(command.keywords)}', "
              f"context '{context}'")
        return finished()

    def _show_result(self, *_):
        """It was not run, which is no failure: the agent is told of it, without what it would have shown or said."""


class Requests:
    """Stands in for the queue of the agent's requests."""

    def submit(self, _, turn):
        done = agent._done_meanwhile(turn.chat)
        api.conversations.trace(turn.message, told=time.time())
        if options.agent:
            ask(turn.request, done)
        else:
            print("  → agent, which is told:\n    " + (done + turn.request + agent._notes(turn.request)).replace("\n", "\n    "))
        return finished()


def ask(request, done):
    def step(update):
        if update["step_type"] == "tool" and update["state"] == "DONE":
            result = update["tool_info"]
            error = (result.get("error") or {}).get("message", "")
            print("    " + " ".join(f"{result.get('output') or ''} {error}".split())[:500])

    started = time.perf_counter()
    answer = session.ask(done + request + agent._notes(request), 120, step)
    print(f"  → agent, {time.perf_counter() - started:.1f} s with what was looked up before: "
          f"{answer or '(none: its command was refused)'}")


assistant = Trial(api)
api.start_hooks = []  # they would start the agent as the user has it
assistant.start()
api.say = lambda *args, **kwargs: None
api.acknowledge = lambda: print("  → nothing, it only asks what is wanted")

agent = sys.modules.get("plugins.antigravity.actions")
if agent:
    agent.print = app.app.print
    agent._requests = Requests()
    api.request_handler(agent.take_request)
    life = sys.modules.get("plugins.life.actions")
    if life and not options.agent:
        life.overviews = lambda topics, adding: [
            f"(here the overview of: {', '.join(topic for topic in topics if topic in known)})"
            for known in [sys.modules["plugins.life.client"].OVERVIEWS] if not adding and known.keys() & set(topics)]
if options.agent:
    if not agent:
        sys.exit("The antigravity plugin is not enabled")
    agent._configure()
    permissions = agent.HOME / "antigravity-cli/settings.json"
    rules = json.loads(permissions.read_text())
    rules["permissions"]["allow"] = [f"command({command})" for command in options.allow]
    permissions.write_text(json.dumps(rules))
    session = agent.Session(agent._command(agent.settings["model"]), cwd=Path.home())
    atexit.register(session.stop)

for request in options.requests:
    print(f"\n{request}")
    assistant.process_trigger(request)
