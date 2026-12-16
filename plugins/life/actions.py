"""
Mail, Telegram, calendar and school through `life`, the command of the user's hub (~/Life/hub). What takes no
understanding is answered here; for other requests notes.yaml tells the agent which commands to use.
"""
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from api import app
from utils.constants import USER_CONFIG_DIR
from utils.system import load_yaml

from .client import LifeError, facts, life, overviews

MOST_MAILS = 100  # each one counted takes a request
MOST_NAMES = 5
# A request in which a word begins with one of these only adds something.
ADDING = ("добав", "запиш", "запланируй", "запомни", "напомни", "напиши", "написать", "отправь", "создай",
          "add", "create", "log", "remind", "send", "write")

_notes = load_yaml(str(Path(__file__).with_name("notes.yaml")))
if (USER_CONFIG_DIR / "life.yaml").exists():
    _notes.update(load_yaml(str(USER_CONFIG_DIR / "life.yaml")) or {})


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("life", key, **kwargs)


def _life(*args):
    """life(); if it fails, the action fails, saying so."""
    try:
        return life(*args)
    except LifeError as e:
        raise app.Failure(_t("unavailable")) from e


@app.action
def unread_mail(**_):
    count = len(_life("gmail", "search-emails", "--unread-only", "--limit", str(MOST_MAILS)))
    key = "none" if not count else "many" if count == MOST_MAILS else "some"
    return app.Result(_t(f"mail.{key}", count=count), detail=f"{count} found" if count else "none found")


@app.action
def unread_messages(**_):
    """Names who wrote; channels and bots, whose usernames always end in "bot", do not count."""
    names = [chat["title"] for chat in _life("telegram", "get-dialogs", "--unread-only", "--limit", "50")["dialogs"]
             if chat["type"] != "channel" and not (chat["username"] or "").lower().endswith("bot")]
    key = "none" if not names else "many" if len(names) > MOST_NAMES else "some"
    return app.Result(_t(f"messages.{key}", names=", ".join(names[:MOST_NAMES])),
                      detail=f"{len(names)} chats" if names else "none found")


@app.action
def lessons(command, **_):
    day = command.parameters["day"]
    found = [lesson for lesson in _life("studieplus", "get-schedule", "--date", day)["lessons"]
             if not lesson["is_cancelled"]]
    if found:
        return app.Result(_t(f"lessons.some.{day}", start=min(lesson["start_time"] for lesson in found),
                             end=max(lesson["end_time"] for lesson in found),
                             subjects=", ".join(lesson["subject"] for lesson in found)), detail=day)
    return app.Result(_t(f"lessons.none.{day}"), detail=day)


@app.action
def events(command, **_):
    day = command.parameters["day"]
    on = str(date.today() + timedelta(days=day == "tomorrow"))
    # An event of the whole day has a date only.
    found = [_t("events.at", time=event["start"][11:16], name=event["summary"]) if "T" in event["start"]
             else event["summary"]
             for event in _life("calendar", "list-events", "--time-min", on, "--time-max", on)["events"]]
    return app.Result(_t(f"events.some.{day}", events=", ".join(found)) if found else _t(f"events.none.{day}"),
                      detail=day)


@app.agent_notes
def notes(request: str) -> str:
    remembered = facts(request)
    words = re.findall(r"\w+", request.lower())
    topics = [name for name, topic in _notes.items()
              if any(word.startswith(tuple(topic["words"])) or word in topic.get("whole", ()) for word in words)]
    if not topics:
        return remembered
    adding = any(word.startswith(ADDING) for word in words)
    return "\n".join([f"Now: {datetime.now():%A %Y-%m-%d %H:%M}", *(_notes[name]["notes"].strip() for name in topics),
                      *overviews(topics, adding), *([remembered] if remembered else [])])
