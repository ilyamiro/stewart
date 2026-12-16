"""What the desktop app shows of the agent's commands: "Looked for emails: invoice" for `life gmail search-emails ...`."""
import json
import re
import shlex
from pathlib import Path

from api import app, shown
from utils.constants import DEFAULT_PLUGINS_DIR, USER_PLUGINS_DIR
from utils.system import load_yaml

MOST_PARTS = 4  # of a command that does several things; more are shown as the command itself
OPERATORS = "&|;\n"
SILENT = {"cd", "sleep", "true", "wait", "export", "exit", "set", "printf", "echo", ":"}  # these say nothing about it
# Words that make it a script, which is shown as it is
SCRIPT = {"for", "while", "until", "if", "case", "function", "{", "(", "[", "[[", "eval", "source", "."}

_known = {tuple(words.split()): about  # of every plugin, enabled or not
          for path in sorted({*DEFAULT_PLUGINS_DIR.glob("*/shown.yaml"), *USER_PLUGINS_DIR.glob("*/shown.yaml")})
          for words, about in (load_yaml(str(path)) or {}).items()}


def _as_run(command: str) -> dict:
    return shown.view("terminal", "Running", "Ran", detail=command, code=True)


def _steps(command: str) -> list | None:
    """
    The commands run one after another: (words, the file it writes or None, whether it goes on in the background). None
    if it is more than a list of commands. Of a pipe only the first one counts, the others work on what it prints.
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars="()<>" + OPERATORS)
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    steps, words, file, piped = [], [], None, False
    try:
        tokens = [*lexer, ";"]
    except ValueError:  # a quote that is not closed
        return None
    tokens = iter(tokens)
    for token in tokens:
        if token and set(token) <= set(OPERATORS):
            if words and not piped:
                steps.append((words, file, token == "&"))
            words, file, piped = [], None, token.strip("\n") in ("|", "|&")
        elif token and set(token) <= set("<>&"):
            if words and words[-1] in ("1", "2"):
                words.pop()  # the 2 of 2>&1
            target = next(tokens, "")
            if "<<" in token:
                return None
            if ">" in token and target not in ("/dev/null", "1", "2"):
                file = target
        elif not words and token in SCRIPT or "$(" in token or "`" in token or token and set(token) <= set("()"):
            return None
        elif words or not re.match(r"\w+=", token):  # not a variable set for the command
            words.append(token)
    return steps


def _option(words: list, names) -> str:
    """The values of the options `names` in `words`, or with "rest" the last word that is no option."""
    if names == "rest":
        rest = [word for word in words if not word.startswith("-")]
        return _short(rest[-1]) if rest else ""
    values = []
    for name in names:
        for word, following in zip(words, [*words[1:], ""]):
            if word == name:
                values.append(following)
            elif word.startswith(name + "="):
                values.append(word[len(name) + 1:])
    return ", ".join(values)


def _short(word: str) -> str:
    """The name of a file, whose folders say little."""
    return Path(word).name or word if word.startswith(("/", "~", "./")) else word


def _about(words: list) -> tuple:
    """The entry of shown.yaml for a command, and the words after those it is found by."""
    words = [Path(words[0]).name, *words[1:]]
    for length in range(min(len(words), 3), 0, -1):
        about = _known.get(tuple(words[:length]))
        if about:
            return about, words[length:]
    return None, words


def _view(words: list, file: str | None, background: bool) -> dict | None:
    if file:
        return shown.view("file-edit", "Writing file", "Wrote file", detail=_short(file))
    if words[0] in SILENT:
        return None
    if words[:3] == ["hyprctl", "dispatch", "exec"]:
        words, background = " ".join(words[3:]).split() or words, True
    started = shown.unwrapped(words) or words
    about, rest = _about(started)
    if about:
        view = shown.view(*about["show"])
        detail = _option(rest, about["with"]) if "with" in about else ""
        return {**view, "detail": detail} if detail else view
    opened = shown.opened(words)
    # Programs run to the end are tools, even if they are applications too.
    if opened and (background or started != words or opened["icon"] != shown.ICONS["application"]["icon"]):
        return opened
    if background or words[0] == "setsid":
        return shown.view("application", "Starting", "Started", detail=Path(started[0]).name)
    return _as_run(shlex.join(words))


def views(command: str) -> list:
    """What `command` does, one view for each thing."""
    steps = _steps(command)
    found = []
    for step in steps or []:
        view = _view(*step)
        if view and view not in found:
            found.append(view)
    return found if 0 < len(found) <= MOST_PARTS else [_as_run(command)]


def _results(output: str) -> list:
    """The JSON values that the commands printed one after another."""
    decoder, results, at = json.JSONDecoder(), [], 0
    while at < len(output):
        try:
            result, at = decoder.raw_decode(output, at)
        except ValueError:
            break
        results.append(result)
        at += len(output[at:]) - len(output[at:].lstrip())
    return results


def _count(result) -> int | None:
    if isinstance(result, dict):
        result = next((value for value in result.values() if isinstance(value, list)), None)
    return len(result) if isinstance(result, list) else None


def _started_by_script(message: dict) -> dict | None:
    """The view of the program that a script started, if it printed which of those it tried that was."""
    if not message["parts"][0].get("code") or "setsid" not in message["input"] or len(message["output"]) > 200:
        return None
    tried = set(re.findall(r"[\w.-]+", message["input"]))
    found = (shown.program([word]) for word in re.findall(r"[\w.-]+", message["output"]) if word in tried)
    program = next(filter(None, found), None)
    return shown.view("application", "Opening app", "Opened app", **program) if program else None


def complete(message: dict):
    """Adds to a command that has ended what its output tells, and the preview of a video or film it opened."""
    started = _started_by_script(message)
    if started:
        app.conversations.update(message, parts=[started])
        return
    steps = [step for step in _steps(message["input"]) or [] if step[0][0] not in SILENT]
    if len(steps) != 1:
        return
    words, _, _ = steps[0]
    view, more = message["parts"][0], {}
    about, _ = _about(words)
    results = _results(message["output"].strip())
    if about and results:
        count = _count(results[0]) if about.get("count") else None
        if count is not None:
            detail = view.get("detail")
            more["detail"] = f"{detail + ', ' if detail else ''}{count or 'none'} found"
        if about.get("result") and isinstance(results[0], dict) and results[0].get(about["result"]):
            more["detail"] = str(results[0][about["result"]])
    address = next((word for word in words if word.startswith("http")), "")
    if words[:3] == ["life", "streaming", "open"] and results:
        address = results[0].get("url") or ""
    if address:
        more |= shown.look_up(address)
    if more:
        app.conversations.update(message, parts=[{**view, **more}])
