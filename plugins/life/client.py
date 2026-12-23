"""The `life` command, and the overviews of a topic that the agent gets with a request, so that it need not ask."""
import json
import logging
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, timedelta

from api import app, shown

log = logging.getLogger("plugin: life")

MAILS = 5
MAX_TEXT = 1200  # characters of a mail
MAX_HOMEWORK = 500  # characters of the homework for a lesson
MAX_DUE = 8  # topics due for review
LAST_SESSIONS = 4  # lines of the study journal on how the last sessions went
MAX_SESSION = 400  # characters of one
MAX_WAIT = 8  # seconds
MAILS_MARGIN = 1  # seconds of MAX_WAIT left for the list of mails when their texts are late
MAX_REMEMBERING = 2  # seconds; it takes less than a tenth of one
_pool = ThreadPoolExecutor(thread_name_prefix="life")


class LifeError(Exception):
    pass


def _run(args, timeout: float):
    return subprocess.run(["life", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                          text=True, timeout=timeout)


def life_text(*args, timeout: float = 30) -> str:
    """What `life <args>` prints, for its programs whose output is not JSON (plan, study)."""
    try:
        ended = _run(args, timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise LifeError(f"life {' '.join(args)}: {e}") from e
    if ended.returncode:
        raise LifeError(f"life {' '.join(args)}: {(ended.stderr or ended.stdout).strip()}")
    return ended.stdout


def life(*args, timeout: float = 30):
    """The result of `life <args>`."""
    try:
        result = json.loads(_run(args, timeout).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise LifeError(f"life {' '.join(args)}: {e}") from e
    if isinstance(result, dict) and result.get("error"):
        raise LifeError(f"life {' '.join(args)}: {result['error']}")
    return result


def _mail() -> str:
    """The newest mails, with the texts that come in time: each is a login of its own, and one may take seconds."""
    started = time.monotonic()
    mails = life("gmail", "search-emails", "--limit", str(MAILS))
    pool = ThreadPoolExecutor(MAILS)
    texts = [pool.submit(life, "gmail", "get-email", "--email-id", mail["id"]) for mail in mails]
    wait(texts, max(0, MAX_WAIT - MAILS_MARGIN - (time.monotonic() - started)))
    pool.shutdown(wait=False, cancel_futures=True)

    def line(mail, text):
        try:
            body = re.sub(r"\s+", " ", re.sub(r"https?://\S+", "", text.result(0)["body"]))[:MAX_TEXT]
        except (LifeError, TimeoutError):  # failed or not come yet: the agent can ask for it
            body = f"(its text: id {mail['id']})"
        return f"{mail['date']}{', unread' if mail['unread'] else ''}, from {mail['from']}: {mail['subject']}\n{body}"

    return f"The {MAILS} newest mails, newest first:\n" + "\n".join(map(line, mails, texts))


def _telegram() -> str:
    def line(chat):
        messages = " / ".join(message["text"][:300] for message in reversed(chat["messages"][:5]))
        return f"{chat['title']} ({chat['type']}, id {chat['id']}), {chat['unread_count']} unread: {messages}"

    return "Unread in Telegram:\n" + "\n".join(map(line, life("telegram", "get-unread")["unread_dialogs"]))


def _chats() -> str:
    chats = life("telegram", "get-dialogs", "--limit", "40")["dialogs"]
    return "Telegram chats with their ids:\n" + "\n".join(f"{chat['title']}: {chat['id']}" for chat in chats
                                                          if chat["type"] != "channel")


def _calendar() -> str:
    today = date.today()
    events = life("calendar", "list-events", "--time-min", str(today), "--time-max", str(today + timedelta(days=7)),
                  "--max-results", "40")["events"]
    return "Calendar of the next 7 days:\n" + "\n".join(
        f"{event['start'][:16]} - {event['end'][:16]} {event['summary']} (id {event['id']})" for event in events)


def _tasks() -> str:
    return "Open tasks:\n" + "\n".join(f"{task['title']}, due {(task['due'] or 'never')[:10]} (id {task['id']})"
                                       for task in life("calendar", "tasks-list")["tasks"])


def _week(day) -> list:
    """The lessons of the week that `day` is in."""
    days = life("studieplus", "get-schedule", "--mode", "week", "--date", str(day))["days"]
    return [lesson for day in days for lesson in day["lessons"]]


def _preparation(lesson) -> str:
    """The homework for a lesson, which the teacher writes there and not among the assignments."""
    return f" Homework for it: {lesson['homework'][:MAX_HOMEWORK]}" if lesson.get("homework") else ""


def _lessons() -> str:
    return "Lessons this week:\n" + "\n".join(
        f"{lesson['date']} {lesson['time']} {lesson['subject']}, {lesson['room']}"
        f"{', CANCELLED' if lesson['is_cancelled'] else ''}. {(lesson.get('note') or '')[:200]}{_preparation(lesson)}"
        for lesson in _week(date.today()))


def _homework() -> str:
    today = date.today()
    with ThreadPoolExecutor(3) as pool:
        tasks = pool.submit(life, "studieplus", "get-assignments", "--status", "open", "--days-ahead", "14")
        weeks = pool.map(_week, (today, today + timedelta(days=7)))
        lessons = [lesson for week in weeks for lesson in week if lesson["date"] >= str(today) and lesson.get("homework")]
        return "\n".join([
            "Homework for the next lessons:",
            *(f"{lesson['date']} {lesson['subject']}.{_preparation(lesson)}" for lesson in lessons),
            "Open assignments:",
            *(f"{task['subject']}: {task['title']}, due {task['due_date']}" for task in tasks.result())])


def _plan() -> str:
    return "The plan for the day (life plan), each item with its number:\n" + life_text("plan").strip()


def _last_sessions() -> list:
    """What was studied last and what comes next, from the journal: a line with the date, then those of that day."""
    day, found = "", []
    for line in life_text("study", "plan", "journal", "days", "7").splitlines():
        if not line.startswith("- "):
            day = line
        elif re.match(r"- \S+ \[[^\]]*\] (session \d|Summary:)", line):
            found.append(f"{day} {line[2:MAX_SESSION]}")
    return found[-LAST_SESSIONS:]


def _study() -> str:
    due = life_text("study", "plan", "due").strip().splitlines()
    return "\n".join(["The study feed, what is best studied next first:", life_text("study", "plan", "feed", "3").strip(),
                      *due[:MAX_DUE + 1], "The last study sessions:", *_last_sessions()])


OVERVIEWS = {"plan": _plan, "study": _study, "mail": _mail, "telegram": _telegram, "calendar": _calendar, "tasks": _tasks,
             "lessons": _lessons, "homework": _homework}
# For requests that only add something there is less to know.
OVERVIEWS_TO_ADD = {"plan": _plan, "telegram": _chats}
# How the desktop app shows that they are looked up
VIEWS = {
    "plan": shown.view("tasks", "Checking the plan", "Checked the plan"),
    "study": shown.view("book", "Checking what to study", "Checked what to study"),
    "mail": shown.view("email", "Looking through the newest emails", "Looked through the newest emails"),
    "telegram": shown.view("telegram", "Looking through Telegram", "Looked through Telegram"),
    "calendar": shown.view("calendar", "Checking the calendar", "Checked the calendar"),
    "tasks": shown.view("tasks", "Checking the tasks", "Checked the tasks"),
    "lessons": shown.view("school", "Checking the timetable", "Checked the timetable"),
    "homework": shown.view("book", "Checking the homework", "Checked the homework"),
}


REMEMBERED = shown.view("memory", "Remembering", "Remembered")


def facts(request: str) -> str:
    """What is saved about the user that `request` names ("write that to my *address*"), or ""."""
    try:
        # As one argument, for a request may begin with a dash.
        found = life("memory", "recall", f"--text={request}", timeout=MAX_REMEMBERING)["facts"]
    except LifeError as e:
        log.warning(f"Could not look into the memory: {e}")
        return ""
    if not found:
        return ""
    saved = "\n".join(f"{fact['name']}: {fact['value']} (id {fact['id']})" for fact in found)
    app.conversations.add("tool", name="memory", title="", input="", output=saved, state="done",
                          parts=[{**REMEMBERED, "detail": ", ".join(fact["name"] for fact in found)}])
    return f"Saved about the user:\n{saved}"


def overviews(topics, adding: bool) -> list[str]:
    """Those of `topics` that have one, all looked up at the same time; what fails or lasts is left to the agent."""
    known = OVERVIEWS_TO_ADD if adding else OVERVIEWS
    found = []
    for topic, lookup, message in [
            (topic, _pool.submit(known[topic]), app.conversations.add(
                "tool", name=topic, title="", input="", output="", state="running", parts=[VIEWS[topic]]))
            for topic in topics if topic in known]:
        try:
            found.append(lookup.result(MAX_WAIT))
            app.conversations.update(message, state="done", output=found[-1])
        except Exception as e:
            log.warning(f"No overview of {topic}: {e!r}")
            app.conversations.update(message, state="error", output=str(e) or "It took too long")
    return found
