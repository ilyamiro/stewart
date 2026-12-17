"""
Connects the desktop app (desktop/) through a Unix socket, one JSON object per line in both directions.

Sent to the app, by `type`: "status" (speaking, thinking, working: the chat the agent thinks in, mic:
listening/asleep/off, agent: its model or null,
models: those it can be switched to and microphones, as {value, title}, version), "chats", "chat", "message" (see api/conversations.py),
"partial" (the speech heard so far), "stream" (the agent's answer so far in `chat`), "voice" (while the user speaks, its loudness in each of audio/input/loudness.py's
bands; then once without any), "loudness" (Stewart's own, of the sound that begins now: levels from 0 to 1, one for each
step seconds) and "settings" (see utils/settings.py;
restart: whether some of them wait for a restart). On connecting it gets the status, the chats and the current chat.

Received: {"type": "send", "text"}, "stop" (the agent), "new_chat", {"type": "open_chat" / "delete_chat", "id"},
{"type": "pin_chat", "id", "pinned"},
"settings", {"type": "set", "key", "value"}, both answered with "settings", "restart", and from `stewart --phone`
{"type": "phone", "unpaired"} when what is for the phone changed (see app/phone.py, which serves the phone app).
"""
import asyncio
import json
import logging
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from utils import settings
from utils.constants import APP_VERSION
from api.conversations import SHOWN
from utils.log import submit_logged
from utils.system import socket_path

log = logging.getLogger("app: server")

MAX_LINE = 1024 * 1024
MAX_UNSENT = 8 * 1024 * 1024  # bytes waiting for an app that does not read them, after which it is dropped


def _line(event_type, details) -> bytes:
    if event_type == "chat":
        details = {**details, "messages": details["messages"][-SHOWN:]}
    return json.dumps({"type": event_type, **details}, ensure_ascii=False).encode() + b"\n"


class Server:
    """Serves the desktop app: its requests in, the assistant's events out."""

    def __init__(self, app):
        self.app = app
        self.api = app.api
        self._status = {"speaking": False, "thinking": False, "working": None, "mic": "off", "agent": None, "models": [],
                        "microphones": [], "version": APP_VERSION}
        self._clients = set()
        self._loop = None
        self._requests = ThreadPoolExecutor(max_workers=1, thread_name_prefix="server")  # one at a time, in order
        self._started = self._values = settings.describe()["values"]  # what this Stewart runs with, and what it has now
        self.api.events.subscribe(self._on_event)
        from app.phone import Phone  # which uses this module's constants
        self.phone = Phone(self)

    def start(self):
        threading.Thread(target=lambda: asyncio.run(self._serve()), daemon=True, name="Server").start()

    async def _serve(self):
        path = socket_path()
        try:
            _, writer = await asyncio.open_unix_connection(path)
            writer.close()
            log.warning(f"Another Stewart is serving {path}; the desktop app stays connected to that one")
            return
        except OSError:
            pass  # nothing there, or a socket left by a Stewart that was killed
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            server = await asyncio.start_unix_server(self._client, path, limit=MAX_LINE)
            path.chmod(0o600)
        except OSError as e:
            log.error(f"The desktop app cannot connect: {e}")
            return
        self._loop = asyncio.get_running_loop()
        self._phone = self._loop.create_task(self.phone.serve())  # kept, or it may be collected
        async with server:
            await server.serve_forever()

    def _on_event(self, event):
        """Called on whichever thread published the event."""
        details = event.details
        if event.type == "status":
            self._status.update(details)
            details = dict(self._status)
        elif event.type == "setting":  # perhaps changed by Stewart itself, see AppAPI.change_setting()
            self._values = {**self._values, details["key"]: details["value"]}
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._broadcast, event.type, details)

    def _broadcast(self, event_type, details):
        if not self._clients and not self.phone.wants(event_type):
            return
        line = _line(event_type, details)
        self.phone.broadcast(event_type, line)
        for writer in list(self._clients):
            if writer.transport.get_write_buffer_size() > MAX_UNSENT:
                writer.transport.abort()
            else:
                writer.write(line)

    async def _client(self, reader, writer):
        for line in self.greeting():
            writer.write(line)
        self._clients.add(writer)
        try:
            async for line in reader:
                self.submit(self.handle, json.loads(line))
        except (OSError, ValueError) as e:
            log.warning(f"The desktop app was disconnected: {e}")
        finally:
            self._clients.discard(writer)
            writer.close()

    def greeting(self) -> list:
        """What an app gets on connecting: the status, the chats and the current chat."""
        conversations = self.api.conversations
        return [_line("status", self._status), _line("chats", {"chats": conversations.chats()}),
                _line("chat", {"id": conversations.current, "messages": list(conversations.messages)})]

    def submit(self, func, message):
        """Runs func(message) on the thread of the apps' requests, one at a time and in order."""
        submit_logged(self._requests, func, message)

    def handle(self, message):
        try:
            match message["type"]:
                case "send":
                    self.app.handle(message["text"].strip(), typed=True)
                case "stop":
                    if "antigravity.agent_stop" in self.api.actions:
                        self.api.actions["antigravity.agent_stop"]()
                case "settings" | "set":
                    self._settings(message)
                case "restart":
                    self._restart()
                case "new_chat":
                    self.api.conversations.new()
                case "open_chat":
                    self.api.conversations.open(message["id"])
                case "delete_chat":
                    self.api.conversations.delete(message["id"])
                case "pin_chat":
                    self.api.conversations.pin(message["id"], bool(message["pinned"]))
                case "phone":
                    self.phone.changed(unpaired=bool(message.get("unpaired")))
        except Exception:
            log.exception(f"Could not handle {message}")

    def _settings(self, message):
        described = settings.respond(message)
        values = described.get("values", {})
        live = settings.live_keys(described) if values else set()
        for key in live:
            if key in self._values and self._values[key] != values[key]:
                settings.set_value(self.api.config, key, values[key])
                self.api.events.publish("setting", key=key, value=values[key])
        described["restart"] = any(values[key] != self._started[key]
                                   for key in values.keys() & self._started.keys() - live)
        self._values = values or self._values
        self.api.events.publish("settings", **described)

    def _restart(self):
        """Starts Stewart again in place of this process, with the conversation that is open."""
        os.environ["STEWART_CHAT"] = self.api.conversations.current
        os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
