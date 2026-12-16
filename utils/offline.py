"""
`stewart --settings`: answers the desktop app while Stewart is not running, as app/server.py would, one JSON object
per line on the standard input and output, until the input is closed. It knows the settings ("settings", "set"; see
utils/settings.py) and the saved conversations: "chats" asks for the list, "open_chat" for a conversation, answered with
"chat", and "pin_chat" and "delete_chat" are as for Stewart, answered with "chats". Opening one here does not change
the one Stewart continues with.
"""
import json
import sys
import traceback

from utils import settings
from utils.conversations import DIRECTORY, SHOWN, Conversations


def _print(event_type, details):
    print(json.dumps({"type": event_type, **details}, ensure_ascii=False), flush=True)


class _Printed:
    """The events of the conversations, printed for the app."""

    def publish(self, event_type, **details):
        _print(event_type, details)


class _Unkept:
    """Where Stewart keeps the conversation it continues with: left alone."""

    def read(self, key):
        return None

    def write(self, key, value):
        pass


def serve(directory=DIRECTORY):
    conversations = None
    for line in sys.stdin:
        try:
            message = json.loads(line)
            if message["type"] in ("settings", "set"):
                _print("settings", settings.respond(message))
                continue
            if conversations is None:
                conversations = Conversations(_Printed(), _Unkept(), directory)
            match message["type"]:
                case "chats":
                    _print("chats", {"chats": conversations.chats()})
                case "open_chat":
                    messages = conversations.messages_of(message["id"])[-SHOWN:]
                    _print("chat", {"id": message["id"], "messages": messages})
                case "pin_chat":
                    conversations.pin(message["id"], bool(message["pinned"]))
                case "delete_chat":
                    conversations.delete(message["id"])
        except Exception:  # the app goes on asking
            traceback.print_exc()
