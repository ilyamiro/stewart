"""
Time, date, day-of-week calculation, cancellable timers, the stopwatch and the pomodoro. Serpantinum, the desktop shell,
shows the timer that rings first and the stopwatch, and holds the pomodoro.
"""
import json
import logging
import math
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import date, datetime, timedelta

from num2words import num2words

from api import app
from utils import phone
from utils.constants import BEEP_SOUND
from utils.lang import en, ru

log = logging.getLogger("plugin: clock")

SCHEDULE_KEY = "clock:scheduled"
_POLL_INTERVAL = 1.0  # short wall-clock checks so sleep doesn't delay rings

_stopwatch_started_at = None
_shell_lock = threading.Lock()  # Serpantinum is told one thing after another, as it was asked
_counting = {}  # "stopwatch", "pomodoro": the view that counts, to stop when it stops
_timers_lock = threading.Lock()
_active_timers: list[dict] = []
_scheduler_thread: threading.Thread | None = None
_scheduler_wake = threading.Event()


def _now() -> datetime:
    """Wall-clock time; patched in tests so no real waiting is needed."""
    return datetime.now()


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("clock", key, **kwargs)


def _format_clock_spoken(dt: datetime) -> str:
    if dt.minute == 0:
        return _t("tell_time_on_the_hour", hour_words=num2words(dt.hour, lang=app.lang),
                  hours=app.lang_utils.count(dt.hour, "hour"))
    return _t("tell_time.variants",
              hour_words=num2words(dt.hour, lang=app.lang),
              minute_words=(num2words(dt.minute, lang=app.lang) if dt.minute >= 10
                            else f"{_t('tell_time.zero')} {num2words(dt.minute, lang=app.lang)}"),
              hours=app.lang_utils.count(dt.hour, "hour"),
              minutes=app.lang_utils.count(dt.minute, "minute"))


@app.action
def tell_time(**_):
    now = _now()
    app.show(detail=f"{now:%H:%M}")
    app.say(_format_clock_spoken(now))


@app.action
def tell_date(**_):
    now = _now()
    app.show(detail=f"{now:%A, %-d %B %Y}")
    day_of_week = _t(f"tell_day.mapping.{now.strftime('%A')}")
    month = _t(f"tell_date.month.{now.strftime('%B')}")
    day_word = _t(f"tell_date.day.{now.day}")
    app.say(_t("tell_date.variants", day_of_week=day_of_week, day=day_word, month=month))


@app.action
def tell_day(context="", **_):
    # Handle relative day offsets like "какой день недели через три дня" / "what day in 3 days".
    lowered = (context or "").lower()
    if any(w in lowered for w in ("через", "назад", "in ", "ago")):
        nums = app.lang_utils.find_num(context)
        if nums and re.search(r"(дн|ден|day)", lowered):
            delta = -nums[0] if ("назад" in lowered or "ago" in lowered) else nums[0]
            target = _now().date() + timedelta(days=delta)
            app.show(detail=f"{target:%A, %-d %B %Y}")
            day_name = _t(f"tell_day.mapping.{target.strftime('%A')}")
            app.say(_t("day_for_date.result", day_of_week=day_name))
            return

    now = _now()
    app.show(detail=f"{now:%A, %-d %B}")
    day = _t(f"tell_day.mapping.{now.strftime('%A')}")
    app.say(_t("tell_day.variants", day_of_week=day))


_PAST_TENSE = re.compile(r"\b(?:был|было|была|были|was|were)\b")


def _split_year(context: str) -> tuple[int | None, list[int]]:
    """The year said in `context`, or None, and the other numbers: "первого две тысячи двадцать седьмого" -> 2027, [1]."""
    def find(text):
        return app.lang_utils.find_num(text, ordinals=True)

    numbers = find(context)
    said_year = re.search(r"\bгод[ау]?\b", context.lower())
    if said_year and len(numbers) > 1:
        before = find(context[:said_year.start()])
        if before:
            year = before.pop()
            return (year if year >= 100 else 2000 + year), before + find(context[said_year.end():])
    for i, number in enumerate(numbers):
        if number >= 1000:
            return number, numbers[:i] + numbers[i + 1:]
    if len(numbers) == 3 and numbers[1] in (19, 20) and 10 <= numbers[2] <= 99:  # "first | twenty | twenty seven"
        return numbers[1] * 100 + numbers[2], numbers[:1]
    return None, numbers


def _resolve_date(month=None, offset=None, context="", today=None) -> date | None:
    """Computes a target date from a month+day/year in context, or a day offset from `today`."""
    today = today or _now().date()
    if offset is not None:
        return today + timedelta(days=int(offset))
    if month is None:
        return None

    m = int(month)
    explicit_year, numbers = _split_year(context or "")
    if len(numbers) != 1 or not 1 <= numbers[0] <= 31:
        return None
    day = numbers[0]

    if explicit_year is not None:
        try:
            return date(explicit_year, m, day)
        except ValueError:
            return None

    # Without a year, assume the next occurrence unless the request asks about the past ("был", "was").
    past = bool(_PAST_TENSE.search((context or "").lower()))
    step = -1 if past else 1
    year = today.year
    for _ in range(8):
        try:
            candidate = date(year, m, day)
        except ValueError:
            if m == 2 and day == 29:
                year += step
                continue
            return None
        if (past and candidate <= today) or (not past and candidate >= today):
            return candidate
        year += step
    return None


def _can_resolve_date(command=None, context="", text="", lang=None, **_) -> bool:
    if command is None:
        return True
    helpers = ru if (lang or app.lang) == "ru" else en
    prev = app.lang_utils
    try:
        # Use the manager's language helpers when validating cross-language in tests.
        app.lang_utils = helpers
        return _resolve_date(
            month=command.parameters.get("month"),
            offset=command.parameters.get("offset"),
            context=context or text,
        ) is not None
    finally:
        app.lang_utils = prev


@app.action(accepts=_can_resolve_date)
def day_for_date(command, context="", **_):
    target = _resolve_date(
        month=command.parameters.get("month"),
        offset=command.parameters.get("offset"),
        context=context,
    )
    if target is None:
        app.say(_t("day_for_date.invalid"))
        return
    app.show(detail=f"{target:%A, %-d %B %Y}")
    day_name = _t(f"tell_day.mapping.{target.strftime('%A')}")
    app.say(_t("day_for_date.result", day_of_week=day_name))


@app.action
def tell_month(**_):
    now = _now()
    app.show(detail=f"{now:%B}")
    month = _t(f"tell_month.mapping.{now.strftime('%B')}")
    app.say(_t("tell_month.variants", month=month))


def _parse_duration(context: str) -> int:
    """Seconds described by e.g. '1 hour 20 minutes' / 'полчаса' / 'half an hour' / '30 seconds'."""
    return app.lang_utils.parse_duration(context)


def serpantinum(*arguments) -> str | None:
    """What `serpantinum ARGUMENTS` prints; None without Serpantinum or with one that has no timers."""
    if not shutil.which("serpantinum"):
        return None
    try:
        done = subprocess.run(["serpantinum", *arguments], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.debug(f"serpantinum {' '.join(arguments)}: {e!r}")
        return None
    if done.returncode:
        log.debug(f"serpantinum {' '.join(arguments)}: {done.stderr.strip()}")
        return None
    return done.stdout


def _in_shell(*commands: tuple):
    """Runs the Serpantinum commands in order, without waiting for them."""
    def run():
        with _shell_lock:
            for arguments in commands:
                serpantinum(*arguments)
    threading.Thread(target=run, daemon=True, name="clock-serpantinum").start()


def _shell_state(kind: str) -> dict | None:
    """Serpantinum's timer, stopwatch or pomodoro: {"running": ..., "remainingMs": ...}, None without it."""
    with _shell_lock:
        printed = serpantinum(kind, "status")
    try:
        return json.loads(printed) if printed else None
    except ValueError:
        return None


def _show_soonest():
    """Serpantinum's one timer counts down to the timer that rings first (caller holds _timers_lock)."""
    if _active_timers:
        left = (min(e["ends_at"] for e in _active_timers) - _now()).total_seconds()
        _in_shell(("timer", "start", f"{max(1, math.ceil(left))}s"))


def _counted(kind: str, **view):
    """The view that counted for `kind` stops counting and shows `view` instead."""
    shown = _counting.pop(kind, None)
    if shown:
        shown.change(since=None, until=None, **view)


def _save_scheduled():
    """Persists active timers to app.runtime (caller holds _timers_lock)."""
    serialized = [
        {
            "id": e["id"],
            "ends_at": e["ends_at"].isoformat(),
            "finish_text": e["finish_text"],
            "missed_text": e["missed_text"],
        }
        for e in _active_timers
    ]
    if serialized:
        app.runtime.write(SCHEDULE_KEY, serialized)
    else:
        app.runtime.delete(SCHEDULE_KEY)


def _ring(entry: dict):
    try:
        app.say_sync(entry["finish_text"])
    except Exception:  # the beeps must be heard even so
        log.exception("Could not announce a finished timer")
    for _ in range(6):
        app.play_sound(str(BEEP_SOUND))


def _tick(now: datetime | None = None) -> list[dict]:
    """Fires every timer whose wall-clock deadline has passed."""
    now = now or _now()
    due = []
    with _timers_lock:
        kept = []
        for entry in _active_timers:
            if entry["ends_at"] <= now:
                due.append(entry)
            else:
                kept.append(entry)
        if due:
            _active_timers[:] = kept
            _save_scheduled()
            _show_soonest()
    for entry in due:
        try:
            _ring(entry)
        except Exception:  # must not end the thread, which the other timers wait for
            log.exception("Could not ring a timer")
    return due


def _scheduler_loop():
    while True:
        _tick()
        with _timers_lock:
            if not _active_timers:
                wait_for = None
            else:
                now = _now()
                soonest = min((e["ends_at"] - now).total_seconds() for e in _active_timers)
                wait_for = max(0.0, min(_POLL_INTERVAL, soonest))
        _scheduler_wake.wait(wait_for)
        _scheduler_wake.clear()


def _ensure_scheduler():
    """Starts the single shared wall-clock scheduler thread if not already running (caller holds _timers_lock)."""
    global _scheduler_thread
    if _scheduler_thread is None or not _scheduler_thread.is_alive():
        _scheduler_thread = threading.Thread(target=_scheduler_loop, daemon=True, name="clock-scheduler")
        _scheduler_thread.start()


def _schedule_entry(ends_at: datetime, finish_text: str, missed_text: str, shown=None) -> dict:
    entry = {
        "id": str(uuid.uuid4()),
        "ends_at": ends_at,
        "finish_text": finish_text,
        "missed_text": missed_text,
        "shown": shown,  # the view that counts down to it
    }
    with _timers_lock:
        _active_timers.append(entry)
        _save_scheduled()
        _show_soonest()
        _ensure_scheduler()
        _scheduler_wake.set()
    return entry


@app.on_start
def restore_scheduled():
    """Restores persisted timers on startup; announces missed ones once without ringing."""
    stored = app.runtime.read(SCHEDULE_KEY) or []
    if not stored:
        return
    now = _now()
    missed = []
    kept = []
    for item in stored:
        try:
            ends_at = datetime.fromisoformat(item["ends_at"])
        except (KeyError, ValueError, TypeError):
            continue
        entry = {
            "id": item.get("id") or str(uuid.uuid4()),
            "ends_at": ends_at,
            "finish_text": item.get("finish_text", ""),
            "missed_text": item.get("missed_text", ""),
        }
        if ends_at <= now:
            missed.append(entry)
        else:
            kept.append(entry)
    with _timers_lock:
        _active_timers[:] = kept
        _save_scheduled()
        if _active_timers:
            _ensure_scheduler()
            _scheduler_wake.set()
    for entry in missed:
        text = entry["missed_text"] or entry["finish_text"]
        if text:
            app.say(text)


def _one_duration(context="", text="", **_) -> bool:
    """Not two timers in one request ("на пять и на десять минут"), of which only one would be set."""
    return not re.search(r"\b(?:и|and)\s+(?:на|for)\b", (context or text).lower())


@app.action(accepts=_one_duration)
def timer(context="", **_):
    total = _parse_duration(context)
    if not total:
        app.say(_t("timer.no_duration"))
        return

    now = _now()
    app.show(detail=str(timedelta(seconds=total)), until=time.time() + total)
    readable = app.lang_utils.seconds_readable(total, accusative=True)
    app.say(_t("timer.started", duration=readable))
    _schedule_entry(
        now + timedelta(seconds=total),
        _t("timer.finished", duration=readable),
        _t("timer.missed", duration=readable),
        app.shown(),
    )


@app.action
def timer_status(**_):
    now = _now()
    with _timers_lock:
        timers = sorted((t for t in _active_timers if t["ends_at"] > now),
                        key=lambda t: t["ends_at"])
    if not timers:
        app.say(_t("timer.none_active"))
        return
    parts = [app.lang_utils.seconds_readable(max(1, round((t["ends_at"] - now).total_seconds()))) for t in timers]
    app.show(detail=", ".join(str(timedelta(seconds=max(1, round((t["ends_at"] - now).total_seconds())))) for t in timers))
    if len(parts) == 1:
        app.say(_t("timer.status_one", remaining=parts[0]))
    else:
        app.say(_t("timer.status_many", count=len(parts), list=", ".join(parts)))


@app.action
def timer_cancel(**_):
    with _timers_lock:
        timers = list(_active_timers)
        if timers:
            _active_timers.clear()
            _save_scheduled()
            _scheduler_wake.set()
            _in_shell(("timer", "reset"))
    if not timers:
        app.say(_t("timer.none_active"))
        return
    for entry in timers:
        if entry.get("shown"):
            entry["shown"].change(until=None)
    app.say(_t("timer.cancelled" if len(timers) == 1 else "timer.cancelled_many", count=len(timers)))


@app.action
def stopwatch(command, **_):
    global _stopwatch_started_at
    if command.parameters["way"] == "on":
        _stopwatch_started_at = time.time()
        _counted("stopwatch")
        _counting["stopwatch"] = app.shown()
        app.show(since=_stopwatch_started_at)
        _in_shell(("stopwatch", "reset"), ("stopwatch", "start"))
        return

    # Serpantinum's stopwatch is the one shown, which may have been started or paused there.
    shell = _shell_state("stopwatch")
    if shell is not None and (shell.get("running") or _stopwatch_started_at is not None):
        seconds = int(shell.get("elapsedMs", 0) / 1000)
        _in_shell(("stopwatch", "pause"))
    elif _stopwatch_started_at is not None:
        seconds = int(time.time() - _stopwatch_started_at)
    else:
        app.say(_t("stopwatch.not_started"))
        return
    _stopwatch_started_at = None
    _counted("stopwatch", detail=str(timedelta(seconds=seconds)))
    app.show(detail=str(timedelta(seconds=seconds)))
    app.say(_t("stopwatch.elapsed", duration=app.lang_utils.seconds_readable(seconds)))


_POMODORO = {"on": "start", "off": "pause", "skip": "skip"}


@app.action
def pomodoro(command, **_):
    """Starts, pauses, skips a phase of or tells the state of Serpantinum's pomodoro."""
    way = command.parameters["way"]
    done = ""
    if way in _POMODORO:
        with _shell_lock:
            done = serpantinum("pomodoro", _POMODORO[way])
    state = _shell_state("pomodoro") if done is not None else None
    if state is None:
        app.say(_t("pomodoro.no_shell"))
        return
    phase = _t(f"pomodoro.phase.{state.get('phase', 'focus')}")
    seconds = max(1, round(state.get("remainingMs", 0) / 1000))
    _counted("pomodoro")
    if state.get("running"):
        _counting["pomodoro"] = app.shown()
        app.show(detail=phase, until=time.time() + seconds)
    else:
        app.show(detail=f"{phase}, {timedelta(seconds=seconds)}")
    key = {"on": "started", "off": "paused", "skip": "skipped"}.get(way, "running" if state.get("running") else "paused")
    app.say(_t(f"pomodoro.{key}", phase=phase, remaining=app.lang_utils.seconds_readable(seconds)))


PHONE_ABOUT = ("будильн", "разбуд", "подъём", "подъем", "телефон", "alarm", "wake", "phone")
PHONE_HOW = """Alarms ring on the user's phone (the Stewart app), not on this computer:
stewart --phone alarm HH:MM [--label TEXT]   the next such time; or 'YYYY-MM-DD HH:MM' for another day
stewart --phone timer DURATION [--label TEXT]   a timer on the phone (10m, 1h30m), only when they ask for one there
stewart --phone cancel ALARM_ID | alarms | timers | all
stewart --phone alarms   the alarms set, as JSON
stewart --phone notify TEXT   a notification on the phone
Each prints "on_phone": true once the phone has it. If false, the phone is not reachable now and gets it as soon as it is:
then say plainly that it is not on the phone yet, so that the user can check the phone. Otherwise say briefly what was
set, with the time."""


@app.agent_notes
def phone_notes(request: str) -> str:
    """How the agent sets alarms on the phone, for the requests that speak of alarms or the phone."""
    if not any(word.startswith(PHONE_ABOUT) for word in re.findall(r"\w+", request.lower())) or not phone.token():
        return ""
    return f"Now: {datetime.now():%A %Y-%m-%d %H:%M}\n{PHONE_HOW}"
