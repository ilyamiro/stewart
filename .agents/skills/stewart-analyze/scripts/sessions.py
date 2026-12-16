#!/usr/bin/env python3
"""
Stewart's recorded sessions, and which of them were analysed.

  sessions.py                  lists the sessions with requests that were not analysed yet, the oldest first
  sessions.py show ID...       what was said and done in them since they were last analysed (--all: from the start,
                               --full: long outputs uncut)
  sessions.py mark ID@TIME...  remembers that they were analysed up to TIME; `show` prints these arguments
  sessions.py find REGEX       the requests of all sessions that match, and what became of each ("." finds all)

An ID may be shortened. A session goes on when it is continued, so the time of the last message is remembered, not
only the session.
"""
import argparse
import functools
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

STATE = Path(os.environ.get("STEWART_STATE_DIR")
             or Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "stewart")
MARKS = STATE / "analysis/analysed.json"  # session id -> time of the last analysed message
CUT = 700  # characters shown of an output or answer
EARLIER = 3  # analysed messages shown before the new ones
LOG_LINE = re.compile(r"stewart - (.+?) - (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3}): \((\w+)\) - (.*)")
ANSWERED = re.compile(r"'.*' answered in ([\d.]+) s: (.*)", re.DOTALL)


def load(path) -> list:
    """The messages of a session; one written again replaces the earlier one (utils/conversations.py)."""
    messages = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            message = json.loads(line)
        except ValueError:
            continue  # cut off when Stewart was killed
        messages[message["id"]] = message
    return sorted(messages.values(), key=lambda message: message["time"])


def sessions() -> dict:
    found = {path.stem: load(path) for path in (STATE / "conversations").glob("*.jsonl")}
    found = {chat: messages for chat, messages in found.items() if any(m["type"] == "user" for m in messages)}
    return dict(sorted(found.items(), key=lambda item: item[1][-1]["time"]))


def marks() -> dict:
    return json.loads(MARKS.read_text()) if MARKS.exists() else {}


def full_id(short, known) -> str:
    matching = [chat for chat in known if chat.startswith(short)]
    if len(matching) != 1:
        sys.exit(f"{len(matching)} sessions begin with '{short}'")
    return matching[0]


def log_entries() -> list:
    """(time, level, text) of every line in the logs; only those of the last ten starts are kept (utils/log.py)."""
    entries = []
    for path in (STATE / "logs").glob("log_*.log"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = LOG_LINE.fullmatch(line)
            if parts:
                _, at, ms, level, text = parts.groups()
                entries.append([datetime.fromisoformat(at).timestamp() + int(ms) / 1000, level, text])
            elif entries:
                entries[-1][2] += "\n" + line
    return sorted(entries)


@functools.cache
def source_now():
    """The start of the store hash default.nix would give the source of the working tree (see default.nix), or None."""
    try:
        return subprocess.run(["nix-instantiate", "--eval", "--expr",
                               "builtins.unsafeDiscardStringContext (toString (import ./default.nix {}).src)"],
                              cwd=Path(__file__).resolve().parents[4], capture_output=True, text=True,
                              timeout=60).stdout.strip().strip('"')[11:23] or None
    except (OSError, subprocess.SubprocessError):
        return None


def build(running) -> str:
    """Which code ran (utils/constants.py), and whether it is that of the working tree now."""
    source = re.search(r"source (\S+)", running)
    if source and source_now():
        running += ": the working tree now" if source[1] == source_now() else ": not the working tree now"
    return running


def trace(message, full) -> list:
    """The lines of what a request's trace tells (app.trace()), by the time each belongs to."""
    found = message.get("trace") or {}
    lines = []
    if found.get("read_as"):
        lines.append((message["time"] + 0.00015, f"  (read as: {found['read_as']})"))
    route = found.get("route")
    if route:
        why = [found["why"]] if found.get("why") else []
        if found.get("unaccounted"):
            why.append("words nothing accounts for: " + " ".join(found["unaccounted"]))
        if found.get("commands") and route != "commands":
            why.append("commands found: " + ", ".join(found["commands"]))
        lines.append((message["time"] + 0.0002, f"  (→ {route}{': ' if why else ''}{'; '.join(why)})"))
    if "sent" in found:
        lines.append((message["time"] + 0.0003, f"  (the agent, {found['model']}, was sent: {cut(found['sent'], full)})"))
    if "answered" in found or "error" in found:
        parts = [f"waited {found['waited']} s" if found.get("waited") else "",
                 f"looked up {found['looked_up']} s" if found.get("looked_up") else "",
                 f"answered in {found['answered']} s" if "answered" in found else f"failed: {found['error']}",
                 "and kept silent: it took this for speech not meant for it" if found.get("silent") else ""]
        end = message["time"] + found.get("waited", 0) + found.get("looked_up", 0) + found.get("answered", 0)
        lines.append((end, f"  (the agent {', '.join(filter(None, parts))})"))
    return lines


def clock(time) -> str:
    return f"{datetime.fromtimestamp(time):%H:%M:%S}"


def cut(text, full) -> str:
    text = text.strip()
    if not full and len(text) > CUT:
        text = f"{text[:CUT]} … ({len(text)} characters)"
    return text.replace("\n", "\n" + " " * 11)


def describe(message, full=False) -> str:
    kind = message["type"]
    if kind == "user":
        return f"USER     {message['text']}"
    if kind == "assistant":
        return f"STEWART  {cut(message['text'], full)}"
    if kind == "unmatched":
        return "NOTHING  no command was found"
    # The overviews looked up for the agent (plugins/life/client.py) have no input.
    who = "AGENT RAN" if message["name"] == "run_command" else "COMMAND  " if message["input"] else "LOOKED UP"
    took = f" {message['ended'] - message['time']:.1f} s" if "ended" in message else ""
    output = cut(message.get("output") or "", full)
    return (f"{who} [{message['state']}{took}] {message['input'] or message['name']}"
            + (f"\n{' ' * 11}{output}" if output else ""))


def show(chat, messages, since, log, full):
    new = [m for m in messages if m["time"] > since]
    if not new:
        print(f"== {chat[:8]}: nothing new\n")
        return
    lines = [(m["time"], describe(m, full)) for m in new]
    ran = None
    for message in new:
        lines += trace(message, full)
        running = (message.get("trace") or {}).get("build")
        if running and running != ran:
            lines.append((message["time"] - 0.0001, f"  (running {build(running)})"))
            ran = running
    traced = any("trace" in m for m in new)
    start, end = new[0]["time"] - 10, new[-1]["time"] + 60
    covered = [entry for entry in log if start <= entry[0] <= end]
    heard = []  # the parts of the next request
    requests = iter([m for m in new if m["type"] == "user"])
    for time, level, text in covered:
        answered = ANSWERED.fullmatch(text)
        if text.startswith("Text recognized: "):
            heard.append(text.removeprefix("Text recognized: "))
        elif text.startswith("User: "):
            request = next(requests, None)
            if request and len(heard) != 1:
                how = "heard in parts: " + " | ".join(heard) if heard else "typed"
                lines.append((request["time"] + 0.0001, f"  ({how})"))
            heard = []
        elif answered and not traced:  # sessions recorded before the trace
            silent = ", and kept silent: it took this for speech not meant for it" if answered[2] == "-" else ""
            lines.append((time, f"  (the agent took {answered[1]} s{silent})"))
        elif text.startswith("Initialized ") or level in ("WARNING", "ERROR", "CRITICAL"):
            lines.append((time, f"  ({level}: {cut(text, full)})"))

    print(f"== {chat[:8]}, {datetime.fromtimestamp(new[0]['time']):%A %Y-%m-%d}" + ("" if covered else ", no log kept"))
    earlier = [m for m in messages if m["time"] <= since][-EARLIER:]
    for message in earlier:
        print(f"{clock(message['time'])}   (analysed before) {describe(message)}")
    for time, line in sorted(lines, key=lambda line: line[0]):
        print(f"{clock(time)}   {line}")
    print(f"-- when analysed: mark {chat[:8]}@{new[-1]['time']!r}\n")


def find(pattern, known):
    for chat, messages in known.items():
        for i, message in enumerate(messages):
            if message["type"] != "user" or not re.search(pattern, message["text"], re.IGNORECASE):
                continue
            became = []
            for after in messages[i + 1:]:
                if after["type"] == "user":
                    break
                became.append("said: " + " ".join(after["text"].split())[:100] if after["type"] == "assistant"
                              else "nothing" if after["type"] == "unmatched"
                              else ("agent: " if after["name"] == "run_command" else "command: ") + after["input"][:100])
            found = message.get("trace") or {}
            route = f"[{found['route']}{': ' + found['why'] if found.get('why') else ''}] " if found.get("route") else ""
            print(f"{datetime.fromtimestamp(message['time']):%Y-%m-%d %H:%M} {chat[:8]}  {message['text']}\n"
                  f"{' ' * 27}→ {route}{'; '.join(became) or 'no reaction'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", nargs="?", choices=["list", "show", "mark", "find"], default="list")
    parser.add_argument("arguments", nargs="*")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--full", action="store_true")
    options = parser.parse_args()
    known, analysed = sessions(), marks()

    if options.action == "find":
        find(" ".join(options.arguments), known)
    elif options.action == "show":
        log = log_entries()
        for short in options.arguments:
            chat = full_id(short, known)
            show(chat, known[chat], 0 if options.all else analysed.get(chat, 0), log, options.full)
    elif options.action == "mark":
        for argument in options.arguments:
            short, _, time = argument.partition("@")
            analysed[full_id(short, known)] = float(time)
        MARKS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        MARKS.write_text(json.dumps({chat: time for chat, time in analysed.items() if chat in known}, indent=2))
    else:
        for chat, messages in known.items():
            new = [m for m in messages if m["type"] == "user" and m["time"] > analysed.get(chat, 0)]
            if new:
                print(f"{chat[:8]}  {datetime.fromtimestamp(new[0]['time']):%Y-%m-%d %H:%M}  {len(new):3} requests  "
                      f"{'continued' if chat in analysed else 'new':9}  {new[0]['text'][:60]}")


if __name__ == "__main__":
    main()
