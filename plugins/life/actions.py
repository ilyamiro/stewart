"""
Everything the user's `life` command does (mail, Telegram, calendar, the plan for the day, school, studying, the log ...), the
command of their hub (~/Life/hub). What takes no understanding is answered here; for other requests notes.yaml tells the
agent which commands to use.
"""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from api import app
from utils.constants import USER_CONFIG_DIR
from utils.lang import lang_helpers
from utils.system import load_yaml

from . import studying
from .client import LifeError, facts, life, life_text, overviews

MOST_MAILS = 100  # each one counted takes a request
MOST_NAMES = 5
MOST_REMINDERS = 5
# A request in which a word begins with one of these only adds something.
ADDING = ("добав", "запиш", "запланируй", "запомни", "напомни", "напиши", "написать", "отправь", "создай",
          "add", "create", "log", "remind", "send", "write")

# What is said for the plan is added as it is, unless a word begins with one of these (a day, a time, another place to
# write it) or is a number: then the agent makes the item.
NOT_AS_SAID = ("сегодн", "завтр", "послезавтр", "понедельн", "вторник", "четверг", "пятниц", "суббот", "воскресен", "утр",
               "вечер", "ночь", "полдень", "важн", "календар", "дневник", "телеграм", "задач", "пункт",
               "today", "tonight", "tomorrow", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
               "sunday", "morning", "evening", "noon", "important", "calendar", "diary", "telegram", "task", "item")
WEDNESDAY = {"среда", "среду"}  # as a beginning it would be that of "средство" too
# What may be said with the number of an item: "отметь второй пункт *плана сделанным*", "mark *the* second item *as done*"
WITH_ITEM = ("номер", "план", "сделан", "выполнен", "готов", "number", "plan", "done", "complete", "finished")
JOINING = {"и", "в", "из", "как", "and", "in", "of", "on", "from", "the", "my", "as", "off"}
WITH_WEIGHT = {"с", "и", "ровно", "сейчас", "сегодня", "and", "a", "point", "exactly", "now", "today", "kg", "кг"}
HALF = ("половин", "half")
WEIGHTS = range(30, 300)  # kilograms; another number was misheard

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


def _events(day: str) -> list:
    """The calendar's events of `day`: what each is called, and that with its time."""
    on = str(date.today() + timedelta(days=day == "tomorrow"))
    # An event of the whole day has a date only.
    return [(event["summary"], _t("events.at", time=event["start"][11:16], name=event["summary"])
             if "T" in event["start"] else event["summary"])
            for event in life("calendar", "list-events", "--time-min", on, "--time-max", on)["events"]]


@app.action
def events(command, **_):
    day = command.parameters["day"]
    try:
        found = [name for _, name in _events(day)]
    except LifeError as e:
        raise app.Failure(_t("unavailable")) from e
    return app.Result(_t(f"events.some.{day}", events=", ".join(found)) if found else _t(f"events.none.{day}"),
                      detail=day)


def _words(text: str) -> list:
    return re.findall(r"\w+", (text or "").lower())


def _as_said(context="", text="", lang=None, **_) -> bool:
    """Whether an item for the plan can be added as it was said, all of it after the words of the command."""
    is_quantity = lang_helpers(lang).is_quantity if lang else app.lang_utils.is_quantity
    words = _words(context)
    return bool(words) and (text or context).endswith(context) and not any(
        word.startswith(NOT_AS_SAID) or word in WEDNESDAY or is_quantity(word) for word in words)


def _numbers(context="", lang=None, **_) -> list:
    """The numbers of the items of the plan in "второй сделанным", or none if anything else was said."""
    helpers = lang_helpers(lang) if lang else app.lang_utils
    if all(helpers.is_quantity(word, "ordinal") or word in JOINING or word.startswith(WITH_ITEM)
           for word in _words(context)):
        return helpers.find_num(context, ordinals=True)
    return []


def _weight(context="", lang=None, **_):
    """The kilograms in "пятьдесят с половиной", "50 5" (50.5 without its point); None if it is anything else."""
    helpers = lang_helpers(lang) if lang else app.lang_utils
    words = _words(context)
    if not all(helpers.is_quantity(word) or word in WITH_WEIGHT for word in words):
        return None
    kilograms, *parts = helpers.find_num(context) or [0]
    if int(kilograms) not in WEIGHTS or len(parts) > 1 or parts and parts[0] not in range(10):
        return None
    if any(word.startswith(HALF) for word in words):
        return None if parts else kilograms + 0.5
    return kilograms + parts[0] / 10 if parts else kilograms


def _kilograms(value) -> str:
    return app.lang_utils.count(int(value) if value == int(value) else value, "kilogram")


@app.action
def plan(command, **_):
    """The plan of `life plan`, and what the calendar has besides."""
    day = command.parameters["day"]
    try:
        items = json.loads(life_text("plan", "show", "--json", "--day", day))["items"]
    except (LifeError, ValueError) as e:
        raise app.Failure(_t("unavailable")) from e
    left = [item for item in items if item["status"] != "done"]
    todo = [_t("events.at", time=item["start"], name=item["text"]) if item["start"] else item["text"]
            for item in left if item["kind"] != "note"]
    notes = [item["text"] for item in left if item["kind"] == "note"]
    said = []
    if todo:
        said.append(_t(f"plan.items.{day}", items="; ".join(todo)))
    elif any(item["kind"] != "note" for item in items):
        said.append(_t("plan.all_done"))
    if notes:
        said.append(_t("plan.notes", notes="; ".join(notes)))
    planned = {item["text"].lower() for item in items}
    try:
        found = [name for summary, name in _events(day) if summary.lower() not in planned]
        if found:
            said.append(_t("plan.events", events=", ".join(found)))
    except LifeError:
        said.append(_t("plan.no_calendar"))
    return app.Result(" ".join(said) if said else _t(f"events.none.{day}"), detail=day)


@app.action(accepts=_as_said)
def plan_add(context="", **_):
    text = context.strip()
    text = text[:1].upper() + text[1:]
    try:
        life_text("plan", "add", "--", text)
    except LifeError as e:
        raise app.Failure(_t("plan.failed")) from e
    return app.Result(_t("plan.added", item=text), detail=text)


@app.action(accepts=lambda **said: bool(_numbers(**said)))
def plan_done(context="", **_):
    try:
        items = {item["num"]: item["text"] for item in json.loads(life_text("plan", "show", "--json"))["items"]}
        numbers = _numbers(context)
        if not numbers or not all(number in items for number in numbers):
            raise app.Failure(_t("plan.no_item"))
        life_text("plan", "done", *map(str, numbers))
    except (LifeError, ValueError) as e:
        raise app.Failure(_t("plan.failed")) from e
    done = "; ".join(items[number] for number in numbers)
    return app.Result(_t("plan.done", items=done), detail=done)


@app.action
def study_next(**_):
    """The first of the study feed, whose lines are "[block] mode  Subject / Topic: title  (key)"."""
    try:
        feed = life_text("study", "plan", "feed", "1")
    except LifeError as e:
        raise app.Failure(_t("unavailable")) from e
    first = re.search(r"^\s*\[[^\]]*\]\s+(\w+)\s+(.+?) / (.+?)  \(\S+\)$", feed, re.MULTILINE)
    if not first:
        return app.Result(_t("study.nothing"), detail="nothing due")
    mode, subject, topic = first.groups()
    half = len(topic) // 2 - 1
    if topic == f"{topic[:half]}: {topic[:half]}":  # the title often only repeats the topic: "Vectors: Vectors"
        topic = topic[:half]
    return app.Result(_t("study.new" if mode == "new" else "study.review", subject=subject, topic=topic), detail=topic)


@app.action
def study_time(command, **_):
    span = command.parameters["span"]
    today = date.today()
    first = today - timedelta(days={"today": 0, "yesterday": 1, "week": today.weekday()}[span])
    last = first if span == "yesterday" else today
    logged = _life("log", "query", "--kind", "study", "--start", str(first), "--end", str(last), "--summary")
    minutes = logged["by_kind"].get("study", {}).get("totals", {}).get("minutes", 0)
    session = span != "yesterday" and studying.current()
    if session:  # it is logged when it ends
        minutes += studying.unlogged(session)
    if not minutes:
        return app.Result(_t(f"study.none.{span}"), detail="none logged")
    return app.Result(_t(f"study.time.{span}", time=app.lang_utils.seconds_readable(minutes * 60)),
                      detail=f"{minutes:g} min")


@app.action
def open_study(**_):
    try:
        life_text("study")
    except LifeError as e:
        raise app.Failure(_t("study.failed")) from e


@app.action
def weight(**_):
    entries = _life("log", "query", "--kind", "weight", "--start", str(date.today() - timedelta(days=365)), "--end", "today",
                    "--limit", "1")["entries"]
    if not entries:
        return app.Result(_t("weight.none"), detail="none logged")
    kilograms, on = entries[-1]["data"]["kg"], datetime.fromisoformat(entries[-1]["ts"])
    return app.Result(_t("weight.last", weight=_kilograms(kilograms), day=_day(on.date())), detail=f"{kilograms:g} kg")


@app.action(accepts=lambda **said: _weight(**said) is not None)
def weight_log(context="", **_):
    kilograms = _weight(context)
    if kilograms is None:
        raise app.Failure(_t("weight.unclear"))
    try:
        life_text("plan", "weight", f"{kilograms:g}")
    except LifeError as e:
        raise app.Failure(_t("weight.failed")) from e
    return app.Result(_t("weight.logged", weight=_kilograms(kilograms)), detail=f"{kilograms:g} kg")


def _day(day: date) -> str:
    """ "today", "tomorrow", "yesterday" or the date, as it is said."""
    near = {0: "today", 1: "tomorrow", -1: "yesterday"}.get((day - date.today()).days)
    return _t(f"day.{near}") if near else _t("day.on", day=day.day, month=_t(f"month.{day.month}"))


@app.action
def reminders(**_):
    """Those that Telegram will send, set by the agent."""
    found = _life("telegram", "list-scheduled")["scheduled"]
    if not found:
        return app.Result(_t("reminders.none"), detail="none found")
    said = []
    for reminder in found[:MOST_REMINDERS]:
        at = datetime.fromisoformat(reminder["send_at"])
        said.append(_t("reminders.at", day=_day(at.date()), time=f"{at:%H:%M}", text=reminder["text"]))
    return app.Result(_t("reminders.many" if len(found) > MOST_REMINDERS else "reminders.some", reminders="; ".join(said)),
                      detail=f"{len(found)} found")


@app.agent_notes
def notes(request: str) -> str:
    remembered = facts(request)
    words = re.findall(r"\w+", request.lower())
    session = studying.current()
    topics = []
    for name, topic in _notes.items():
        if (name == "session" and session or not set(topics).isdisjoint(topic.get("with", ()))
                or any(word.startswith(tuple(topic.get("words", ()))) or word in topic.get("whole", ()) for word in words)):
            topics.append(name)
    if not topics:
        return remembered
    adding = any(word.startswith(ADDING) for word in words)
    # What to study is in the plan for the day too.
    looked_up = ["plan", *topics] if "study" in topics and "plan" not in topics else topics
    return "\n".join([f"Now: {datetime.now():%A %Y-%m-%d %H:%M}", *(_notes[name]["notes"].strip() for name in topics),
                      *([studying.status()] if "session" in topics else []), *overviews(looked_up, adding),
                      *([remembered] if remembered else [])])
