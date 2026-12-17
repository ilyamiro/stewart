"""
The phone app (a separate project, see app/phone.py for its protocol): Stewart's conversations on the phone, over the
user's Tailscale network, and what only the phone does, alarms and notifications. `stewart --phone` pairs it and is
how the agent sets alarms.

The phone is paired once: the token in USER_CONFIG_DIR/phone.json stays until `stewart --phone unpair`. Commands for
the phone wait in USER_STATE_DIR/phone.json until it confirms them, so that they arrive also when the phone or Stewart
was away. That file also keeps the phone's alarms as it last told them, and the ids of its requests already taken. Both
Stewart and `stewart --phone` change it, under a lock.
"""
import fcntl
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from urllib.parse import urlencode

from utils.constants import USER_CONFIG_DIR, USER_STATE_DIR
from utils.system import socket_path

PORT = 47823
TOKEN = USER_CONFIG_DIR / "phone.json"
STATE = USER_STATE_DIR / "phone.json"
SEEN = 500  # request ids remembered, so that one sent again is not run twice
CONFIRM_WITHIN = 5  # seconds `stewart --phone` waits for the phone to confirm a command
USAGE = """stewart --phone pair | unpair
stewart --phone alarm HH:MM|'YYYY-MM-DD HH:MM' [--label TEXT]
stewart --phone timer DURATION [--label TEXT]      (DURATION: 10m, 90s, 1h30m)
stewart --phone cancel ALARM_ID | alarms | timers | all
stewart --phone notify TEXT [--title TEXT]
stewart --phone alarms"""


def token() -> str | None:
    try:
        return json.loads(TOKEN.read_text(encoding="utf-8"))["token"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _new_token() -> str:
    value = secrets.token_urlsafe(32)
    TOKEN.parent.mkdir(parents=True, exist_ok=True)
    temporary = TOKEN.with_suffix(".tmp")
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"token": value}, f)
    temporary.replace(TOKEN)
    return value


def tailnet() -> dict | None:
    """This computer in the tailnet: {ip, dns, name}, or None while Tailscale is not installed or not connected."""
    try:
        status = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True,
                                           timeout=5).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    me = status.get("Self") or {}
    ips = [ip for ip in me.get("TailscaleIPs") or [] if "." in ip]
    if status.get("BackendState") != "Running" or not ips:
        return None
    return {"ip": ips[0], "dns": (me.get("DNSName") or "").rstrip("."), "name": me.get("HostName") or socket.gethostname()}


def link(address: dict, value: str) -> str:
    """The stewart://pair link the phone opens to pair, with this computer's `address` and the token `value`."""
    return "stewart://pair?" + urlencode({"host": address["ip"], "name": address["name"], "dns": address["dns"],
                                          "port": PORT, "token": value})


@contextmanager
def _state():
    """The state file's contents, saved afterwards; only one process has it at a time."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        state.setdefault("commands", [])
        state.setdefault("alarms", [])
        state.setdefault("seen", [])
        yield state
        temporary = STATE.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        temporary.replace(STATE)


def pending() -> list:
    """The commands the phone has not confirmed yet, oldest first."""
    with _state() as state:
        return list(state["commands"])


def confirm(command_id: str):
    """The phone confirmed the command: it is not sent again."""
    with _state() as state:
        state["commands"] = [c for c in state["commands"] if c["id"] != command_id]


def first_time(request_id: str) -> bool:
    """Whether the phone's request with this id is new; it is remembered as taken."""
    with _state() as state:
        if request_id in state["seen"]:
            return False
        state["seen"] = (state["seen"] + [request_id])[-SEEN:]
        return True


def report(alarms: list):
    """The phone's own list of its alarms, sent on connecting and when it changes."""
    with _state() as state:
        state["alarms"] = [a for a in alarms if isinstance(a, dict)]


def _queue(command: dict) -> dict:
    command = {"type": "command", "id": uuid.uuid4().hex, **command}
    with _state() as state:
        state["commands"].append(command)
    return command


def alarm(at: float, label: str = "", kind: str = "alarm") -> dict:
    return _queue({"command": "alarm", "alarm": uuid.uuid4().hex[:8], "at": at, "label": label, "kind": kind})


def cancel(alarm_id: str = None, kind: str = None) -> dict:
    """Cancels an alarm by its id, or all of `kind`, or all; alarms that were not sent yet are not sent at all."""
    def cancelled(command):
        return command["command"] == "alarm" and (command["alarm"] == alarm_id if alarm_id else
                                                 kind in (None, command["kind"]))
    with _state() as state:
        state["commands"] = [c for c in state["commands"] if not cancelled(c)]
    return _queue({"command": "cancel", "alarm": alarm_id, "kind": kind})


def notify(text: str, title: str = "Stewart") -> dict:
    """Queues a notification for the phone."""
    return _queue({"command": "notify", "title": title, "text": text})


def alarms() -> list:
    """The alarms the phone has, and those on their way to it."""
    with _state() as state:
        known = {a.get("alarm"): {**a, "on_phone": True} for a in state["alarms"]}
        for command in state["commands"]:
            if command["command"] == "alarm":
                known[command["alarm"]] = {key: command[key] for key in ("alarm", "at", "label", "kind")}
                known[command["alarm"]]["on_phone"] = False
            elif command["command"] == "cancel":
                known = {key: a for key, a in known.items()
                         if not (key == command["alarm"] if command["alarm"] else
                                 command["kind"] in (None, a.get("kind")))}
    return sorted(known.values(), key=lambda a: a.get("at", 0))


def when(text: str, now: datetime = None) -> float:
    """The time of "HH:MM" (the next such) or "YYYY-MM-DD HH:MM"."""
    now = now or datetime.now()
    text = text.strip()
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()
    except ValueError:
        pass
    found = re.fullmatch(r"(\d{1,2})[:.](\d{2})", text)
    if not found or int(found[1]) > 23 or int(found[2]) > 59:
        raise ValueError(f"Not a time: {text!r}, give HH:MM or 'YYYY-MM-DD HH:MM'")
    at = now.replace(hour=int(found[1]), minute=int(found[2]), second=0, microsecond=0)
    return (at if at > now else at + timedelta(days=1)).timestamp()


def duration(text: str) -> float:
    """The seconds of "10m", "90s", "1h30m"."""
    found = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", text.strip().lower())
    if not found or not any(found.groups()):
        raise ValueError(f"Not a duration: {text!r}, give e.g. 10m, 90s or 1h30m")
    hours, minutes, seconds = (int(part or 0) for part in found.groups())
    return hours * 3600 + minutes * 60 + seconds


def _poke(**message):
    """Tells a running Stewart that the state changed, so that a connected phone gets it at once."""
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(2)
            connection.connect(str(socket_path()))
            connection.sendall(json.dumps({"type": "phone", **message}).encode() + b"\n")
    except OSError:
        pass  # not running: it sends the commands when it starts


def _wait_for_confirmation(command_id: str, within: float = CONFIRM_WITHIN) -> bool:
    """Whether the phone confirms the command within `within` seconds; a confirmed alarm is set on it."""
    deadline = time.monotonic() + within
    while True:
        if all(c["id"] != command_id for c in pending()):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)


def _option(args: list, name: str, default: str = "") -> str:
    if name in args:
        at = args.index(name)
        value = args[at + 1] if at + 1 < len(args) else ""
        del args[at:at + 2]
        return value
    return default


def _format_time(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%Y-%m-%d %H:%M")


def run(args: list):
    """`stewart --phone ARGUMENTS`: text to print, or what to print as JSON."""
    args = list(args)
    subcommand = args.pop(0) if args else ""
    if subcommand == "pair":
        address = tailnet()
        if address is None:
            raise ValueError("Tailscale is not connected on this computer: run `sudo tailscale up` first")
        paired = link(address, token() or _new_token())
        _poke()
        if shutil.which("qrencode"):
            code = subprocess.run(["qrencode", "-t", "ansiutf8", paired], capture_output=True, text=True).stdout
        else:
            code = "(install qrencode to see it as a QR code)\n"
        return f"{code}\nScan it in the Stewart app, or pair it over USB:\n" \
               f"adb shell am start -d '{paired}'\n\nThe phone stays paired until `stewart --phone unpair`."
    if subcommand == "unpair":
        TOKEN.unlink(missing_ok=True)
        _poke(unpaired=True)
        return "The phone is unpaired; `stewart --phone pair` pairs it again with a new code."
    if token() is None:
        raise ValueError("No phone is paired: `stewart --phone pair`")
    if subcommand == "alarm" and args:
        label = _option(args, "--label")
        command = alarm(when(" ".join(args)), label)
    elif subcommand == "timer" and args:
        label = _option(args, "--label")
        command = alarm(time.time() + duration("".join(args)), label, "timer")
    elif subcommand == "cancel" and len(args) == 1:
        target = args[0]
        command = cancel(**({"kind": target[:-1]} if target in ("alarms", "timers") else
                            {} if target == "all" else {"alarm_id": target}))
    elif subcommand == "notify" and args:
        title = _option(args, "--title", "Stewart")
        command = notify(" ".join(args), title)
    elif subcommand == "alarms" and not args:
        return [{**a, "at": _format_time(a["at"])} for a in alarms() if "at" in a]
    else:
        raise ValueError(USAGE)
    _poke()
    shown = {**command, "at": _format_time(command["at"])} if "at" in command else command
    shown["on_phone"] = _wait_for_confirmation(command["id"])
    if not shown["on_phone"]:
        shown["note"] = "The phone is not reachable now: this waits and is done as soon as it connects"
    return {key: value for key, value in shown.items() if key not in ("type", "id")}
