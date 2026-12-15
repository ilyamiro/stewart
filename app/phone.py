"""
Connects the phone app over the user's Tailscale network: TCP on this computer's tailnet address only (never the LAN),
port utils.phone.PORT, one JSON object per line in both directions, as with the desktop app (app/server.py). The app's
repository has the whole protocol in PROMPT.md; in short:

The phone first sends {"type": "hello", "token", "device", "name", "app"}. With the token of `stewart --phone pair` it
gets "welcome" (`name` of this computer, `version`), then "status", "chats" and "chat" as the desktop app does, then
the commands waiting for it; with another, "denied". Afterwards it gets "status", "chats", "chat", "message" and
"stream" as they happen, "pong" for its "ping", and {"type": "command", "id", "command": alarm/cancel/notify, …}
(see utils/phone.py), each again on every connection until it sends {"type": "ack", "id"}.

Received: {"type": "send", "id", "text", "time", "chat"}, answered with {"type": "ack", "id"} and run once whatever
the number of times it arrives, in the conversation `chat` if given; "stop", "new_chat", "open_chat", "delete_chat"
and "pin_chat" as from the desktop app; {"type": "alarms", "alarms"}, the phone's alarms; "ack" and "ping".
"""
import asyncio
import hmac
import json
import logging

from app.server import MAX_LINE, MAX_UNSENT
from utils import phone
from utils.constants import APP_VERSION

log = logging.getLogger("app: phone")

FORWARDED = {"status", "chats", "chat", "message", "stream"}  # of the events the desktop app gets
FROM_DESKTOP = {"stop", "new_chat", "open_chat", "delete_chat", "pin_chat"}  # handled as the desktop app's are
HELLO_WITHIN = 10  # seconds
SILENT_FOR = 90  # seconds without anything from the phone (it pings every 25) after which it is gone
RETRY = 30  # seconds between looks for the tailnet while it is not there


def _line(message: dict) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode() + b"\n"


class Phone:
    def __init__(self, server):
        self.server = server
        self._clients = set()
        self._loop = None

    async def serve(self):
        """Listens on the tailnet address once a phone is paired and Tailscale is up; looks again until then."""
        self._loop = asyncio.get_running_loop()
        said = None
        while True:
            address = await asyncio.to_thread(phone.tailnet) if phone.token() else None
            if address:
                try:
                    listener = await asyncio.start_server(self._client, address["ip"], phone.PORT,
                                                          limit=MAX_LINE)
                except OSError as e:
                    if said != "error":
                        log.warning(f"The phone cannot connect to {address['ip']}:{phone.PORT}: {e}")
                    said = "error"
                else:
                    log.info(f"The phone connects to {address['ip']}:{phone.PORT}")
                    async with listener:
                        await listener.serve_forever()
            elif said is None:
                log.info("No phone: none is paired (`stewart --phone pair`) or Tailscale is not connected")
                said = "waiting"
            await asyncio.sleep(RETRY)

    def wants(self, event_type) -> bool:
        return bool(self._clients) and event_type in FORWARDED

    def broadcast(self, event_type, line: bytes):
        """On the server's loop."""
        if self.wants(event_type):
            for writer in list(self._clients):
                self._write(writer, line)

    def changed(self, unpaired=False):
        """`stewart --phone` changed the commands or the pairing; called on any thread."""
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._send_pending if not unpaired else self._drop_all)

    def _write(self, writer, line: bytes):
        if writer.transport.get_write_buffer_size() > MAX_UNSENT:
            writer.transport.abort()
        else:
            writer.write(line)

    def _send_pending(self):
        commands = phone.pending()
        for writer in list(self._clients):
            for command in commands:
                self._write(writer, _line(command))

    def _drop_all(self):
        for writer in list(self._clients):
            writer.transport.abort()

    async def _client(self, reader, writer):
        peer = writer.get_extra_info("peername")
        try:
            hello = json.loads(await asyncio.wait_for(reader.readline(), HELLO_WITHIN))
            expected = phone.token()
            given = hello.get("token") if isinstance(hello, dict) and hello.get("type") == "hello" else None
            if not (expected and isinstance(given, str) and hmac.compare_digest(given.encode(), expected.encode())):
                log.warning(f"Refused a phone with a wrong token from {peer}")
                writer.write(_line({"type": "denied"}))
                await writer.drain()
                return
            log.info(f"The phone connected: {hello.get('name')} ({peer[0]}), app {hello.get('app')}")
            address = await asyncio.to_thread(phone.tailnet)
            writer.write(_line({"type": "welcome", "name": (address or {}).get("name", ""),
                                "version": APP_VERSION}))
            for line in self.server.greeting():
                writer.write(line)
            for command in phone.pending():
                writer.write(_line(command))
            self._clients.add(writer)
            while line := await asyncio.wait_for(reader.readline(), SILENT_FOR):
                self._received(writer, json.loads(line))
        except (TimeoutError, OSError, ValueError, asyncio.IncompleteReadError) as e:
            log.info(f"The phone was disconnected: {e!r}")
        finally:
            self._clients.discard(writer)
            writer.close()

    def _received(self, writer, message):
        if not isinstance(message, dict):
            return
        kind = message.get("type")
        if kind == "ping":
            writer.write(_line({"type": "pong"}))
        elif kind == "send" and isinstance(message.get("id"), str) and isinstance(message.get("text"), str):
            if phone.first_time(message["id"]):
                self.server.submit(self._request, message)
            writer.write(_line({"type": "ack", "id": message["id"]}))
        elif kind == "ack" and isinstance(message.get("id"), str):
            phone.confirmed(message["id"])
        elif kind == "alarms" and isinstance(message.get("alarms"), list):
            phone.report(message["alarms"])
        elif kind in FROM_DESKTOP:
            self.server.submit(self.server.handle, message)

    def _request(self, message):
        """On the server's request thread, in turn with the desktop app's."""
        conversations = self.server.api.conversations
        chat = message.get("chat")
        if isinstance(chat, str) and chat != conversations.current:
            conversations.open(chat)
        text = message["text"].strip()
        if text:
            self.server.app.handle(text, typed=True, via="phone")
