"""The conversations the desktop app shows, kept as files.
"""
import json
import logging
import os
import threading
import time
import uuid

from utils.constants import USER_STATE_DIR

log = logging.getLogger("API: conversations")

DIRECTORY = USER_STATE_DIR / "conversations"
NEW_AFTER = 12 * 3600  # seconds without requests after which the next one starts a new conversation
TITLE_LENGTH = 60
SHOWN = 200  # the last messages of a conversation that the desktop app is sent
PINNED = "pinned.json"  # the ids of the pinned conversations


class Conversations:
    """
    What was said and done, as shown by the desktop app (desktop/). Each conversation is a file of messages, one
    JSON object per line; a changed message is appended again and replaces the earlier one with its `id`.

    Messages have a `type`: user, assistant (with the `feeling` Stewart's face shows along with it, if any), tool (`name`, `input`, `output`, `parts`: the views of what it does, see
    api/shown.py, `state`: running, done, error or stopped, `ended` once it is no longer running and, for a voice
    command, the `request` it was said in and the `answer` its action gave) or unmatched (no
    command was found in the request). A request has a `trace` too, for the analysis of the sessions (see trace()).

    The pinned ones are listed in pinned.json. While Stewart is not running, `stewart --settings` lists, opens, pins and
    deletes them for the desktop app with this class too (see utils/offline.py).

    Published events: "message" (added or changed), "chat" (another conversation was opened: `id`, `messages`) and
    "chats" (the list of conversations changed).
    """

    def __init__(self, events, runtime, directory=DIRECTORY):
        self.events = events
        self.runtime = runtime
        self.directory = directory
        self._lock = threading.RLock()
        self._chats = self._load_chats()  # id -> {"id", "title", "time"}; only those with a request
        self._pinned = self._load_pinned()
        # The desktop app starts Stewart with the conversation it shows, or with "new".
        chosen = os.environ.pop("STEWART_CHAT", None)
        self.current = chosen or runtime.read("conversation")
        chat = self._chats.get(self.current)
        if chat and (chosen or time.time() - chat["time"] < NEW_AFTER):
            self.messages = self._load(self.current)
            self._last_request = time.time() if chosen else chat["time"]
            runtime.write("conversation", self.current)
        else:
            self.current = uuid.uuid4().hex
            self.messages = []
            self._last_request = time.time()

    def chats(self) -> list:
        """The conversations as {id, title, time, pinned}: the pinned ones first, each the latest first."""
        with self._lock:
            chats = [{**chat, "pinned": chat["id"] in self._pinned} for chat in self._chats.values()]
            return sorted(chats, key=lambda chat: (chat["pinned"], chat["time"]), reverse=True)

    def add(self, message_type: str, chat: str = None, **fields) -> dict:
        """
        Adds a message to the current conversation, or to `chat` (not of a user), the conversation a request was made in
        and that may have been left since, and returns it.
        """
        with self._lock:
            if chat is not None and chat != self.current:
                message = {"id": uuid.uuid4().hex, "chat": chat, "type": message_type, "time": time.time(), **fields}
                if chat in self._chats:
                    self._write(chat, [message])
                return message
            if message_type == "user":
                if self.current in self._chats and time.time() - self._last_request > NEW_AFTER:
                    self.new()
                self._last_request = time.time()
            message = {"id": uuid.uuid4().hex, "chat": self.current, "type": message_type, "time": time.time(), **fields}
            self.messages.append(message)
            if message_type == "user":
                chat = self._chats.get(self.current)
                if chat:
                    chat["time"] = message["time"]
                    self._write(self.current, [message])
                else:  # a conversation is kept from its first request on
                    self._chats[self.current] = self._describe(message)
                    self._write(self.current, self.messages)
                    self.runtime.write("conversation", self.current)
                self.events.publish("chats", chats=self.chats())
            elif self.current in self._chats:
                self._write(self.current, [message])
            self.events.publish("message", message=dict(message))
            return message

    def update(self, message: dict, **fields):
        """Changes a message returned by add(), even when another conversation has been opened since."""
        with self._lock:
            if fields.get("state", "running") != "running" and "ended" not in message:
                fields["ended"] = time.time()
            message.update(fields)
            if message["chat"] in self._chats:
                self._write(message["chat"], [message])
            if message["chat"] == self.current:
                # Loaded again if the conversation was left and opened since: that copy is the one shown.
                self.messages = [message if kept["id"] == message["id"] else kept for kept in self.messages]
                self.events.publish("message", message=dict(message))

    def messages_of(self, chat: str) -> list:
        """The messages of the conversation `chat`, which need not be the current one."""
        with self._lock:
            if chat == self.current:
                return list(self.messages)
            return self._load(chat) if chat in self._chats else []

    def trace(self, message: dict, **fields):
        """
        Records in a request's `trace` what the user does not see but an analysis of the session needs: where the
        request went and why, what the agent was sent, how long each part took. It is only written, not shown.
        """
        with self._lock:
            message["trace"] = {**message.get("trace", {}), **fields}
            if message["chat"] in self._chats:
                self._write(message["chat"], [message])

    def new(self):
        with self._lock:
            self._open(uuid.uuid4().hex, [])

    def open(self, chat: str):
        with self._lock:
            if chat in self._chats and chat != self.current:
                self._open(chat, self._load(chat))

    def pin(self, chat: str, pinned: bool):
        with self._lock:
            if chat not in self._chats or (chat in self._pinned) == pinned:
                return
            self._write_pinned([c for c in self._pinned if c != chat] + ([chat] if pinned else []))
            self.events.publish("chats", chats=self.chats())

    def delete(self, chat: str):
        with self._lock:
            if self._chats.pop(chat, None) is None:
                return
            self._path(chat).unlink(missing_ok=True)
            if chat in self._pinned:
                self._write_pinned([c for c in self._pinned if c != chat])
            self.events.publish("chats", chats=self.chats())
            if chat == self.current:
                self.new()

    def _open(self, chat, messages):
        self.current = chat
        self.messages = messages
        self._last_request = time.time()
        self.runtime.write("conversation", chat)
        self.events.publish("chat", id=chat, messages=list(messages))

    def _path(self, chat):
        return self.directory / f"{chat}.jsonl"

    @staticmethod
    def _describe(message) -> dict:
        title = " ".join(message["text"].split())
        if len(title) > TITLE_LENGTH:
            title = title[:TITLE_LENGTH].rstrip() + "…"
        return {"id": message["chat"], "title": title, "time": message["time"]}

    def _write(self, chat, messages):
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(self._path(chat), "a", encoding="utf-8") as f:
                f.writelines(json.dumps(message, ensure_ascii=False) + "\n" for message in messages)
        except OSError as e:
            log.error(f"Could not save the conversation: {e}")

    def _load(self, chat) -> list:
        messages = {}
        with open(self._path(chat), encoding="utf-8") as f:
            for line in f:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue  # cut off when Stewart was killed
                messages[message["id"]] = message
        for message in messages.values():
            if message.get("state") == "running":
                message["state"] = "stopped"
        return list(messages.values())

    def _load_pinned(self) -> list:
        try:
            pinned = json.loads((self.directory / PINNED).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [chat for chat in pinned if isinstance(chat, str) and chat in self._chats]

    def _write_pinned(self, pinned):
        self._pinned = pinned
        path = self.directory / PINNED
        try:
            if not pinned:
                path.unlink(missing_ok=True)
                return
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(pinned), encoding="utf-8")
            temporary.replace(path)
        except OSError as e:
            log.error(f"Could not save the pinned conversations: {e}")

    def _load_chats(self) -> dict:
        chats = {}
        for path in self.directory.glob("*.jsonl"):
            requests = [m for m in self._load(path.stem) if m["type"] == "user"]
            if requests:
                chats[path.stem] = {**self._describe(requests[0]), "time": requests[-1]["time"]}
        return chats
