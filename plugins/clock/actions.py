"""Time, date, day-of-week calculation, cancellable timers, alarms and the stopwatch."""
import re
import threading
import time
from datetime import date, datetime, timedelta

from num2words import num2words

from api import app
from utils.constants import BEEP_SOUND

_stopwatch_started_at = None
_timers_lock = threading.Lock()
_active_timers: list[dict] = []


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("clock", key, **kwargs)


def _sleep_or_cancel(event: threading.Event, seconds: float) -> bool:
    """Waits up to `seconds`; returns True if cancelled before time expired."""
    return event.wait(seconds)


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


def _format_short_time(dt: datetime) -> str:
    if dt.minute == 0:
        return app.lang_utils.count(dt.hour, "hour") if app.lang == "ru" else f"{num2words(dt.hour, lang='en')} o'clock"
    minute_words = (num2words(dt.minute, lang=app.lang) if dt.minute >= 10
                    else f"{_t('tell_time.zero')} {num2words(dt.minute, lang=app.lang)}")
    return f"{num2words(dt.hour, lang=app.lang)} {minute_words}"


@app.action
def tell_time(**_):
    now = datetime.now()
    app.show(detail=f"{now:%H:%M}")
    app.say(_format_clock_spoken(now))


@app.action
def tell_date(**_):
    now = datetime.now()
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
            target = date.today() + timedelta(days=delta)
            app.show(detail=f"{target:%A, %-d %B %Y}")
            day_name = _t(f"tell_day.mapping.{target.strftime('%A')}")
            app.say(_t("day_for_date.result", day_of_week=day_name))
            return

    now = datetime.now()
    app.show(detail=f"{now:%A, %-d %B}")
    day = _t(f"tell_day.mapping.{now.strftime('%A')}")
    app.say(_t("tell_day.variants", day_of_week=day))


def _resolve_date(month=None, offset=None, context="", today=None) -> date | None:
    """Computes a target date from a month+day/year in context, or a day offset from `today`."""
    today = today or date.today()
    if offset is not None:
        return today + timedelta(days=int(offset))
    if month is None:
        return None

    # Extract day (preferring compound ordinals like "двадцать пятого" / "twenty fifth") and optional 4-digit year.
    nums = app.lang_utils.find_num(context)
    year = next((n for n in nums if n >= 1000), today.year)
    ordinal = app.lang_utils.find_ordinal(context)
    if ordinal and 1 <= ordinal <= 31:
        day = ordinal
    else:
        non_year = [n for n in nums if 1 <= n <= 31]
        day = non_year[0] if non_year else None
    if day is None:
        return None
    try:
        return date(year, int(month), day)
    except ValueError:
        return None


@app.action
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
    app.show(detail=f"{datetime.now():%B}")
    month = _t(f"tell_month.mapping.{datetime.now().strftime('%B')}")
    app.say(_t("tell_month.variants", month=month))


def _parse_duration(context: str) -> int:
    """Seconds described by e.g. '1 hour 20 minutes' / 'полчаса' / 'half an hour' / '30 seconds'."""
    return app.lang_utils.parse_duration(context)


def _prune_expired(now: datetime | None = None):
    now = now or datetime.now()
    with _timers_lock:
        _active_timers[:] = [t for t in _active_timers if not t["cancel"].is_set() and t["ends_at"] > now]


def _start_countdown(kind: str, total: float, ends_at: datetime, finish_text: str):
    cancel = threading.Event()
    entry = {"kind": kind, "duration": total, "ends_at": ends_at, "cancel": cancel}
    with _timers_lock:
        _active_timers.append(entry)

    def countdown():
        cancelled = _sleep_or_cancel(cancel, total)
        with _timers_lock:
            if entry in _active_timers:
                _active_timers.remove(entry)
        if cancelled:
            return
        app.say_sync(finish_text)
        for _ in range(6):
            app.play_sound(str(BEEP_SOUND))

    threading.Thread(target=countdown, daemon=True, name=kind).start()
    return entry


@app.action
def timer(context="", **_):
    total = _parse_duration(context)
    if not total:
        app.say(_t("timer.no_duration"))
        return

    app.show(detail=str(timedelta(seconds=total)))
    readable = app.lang_utils.seconds_readable(total, accusative=True)
    app.say(_t("timer.started", duration=readable))
    _start_countdown("timer", total, datetime.now() + timedelta(seconds=total),
                     _t("timer.finished", duration=readable))


@app.action
def timer_status(**_):
    now = datetime.now()
    _prune_expired(now)
    with _timers_lock:
        timers = sorted((t for t in _active_timers if t["kind"] == "timer"), key=lambda t: t["ends_at"])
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
    _prune_expired()
    with _timers_lock:
        timers = [t for t in _active_timers if t["kind"] == "timer"]
        for t in timers:
            t["cancel"].set()
            _active_timers.remove(t)
    if not timers:
        app.say(_t("timer.none_active"))
        return
    app.say(_t("timer.cancelled" if len(timers) == 1 else "timer.cancelled_many", count=len(timers)))


_RU_HALF_HOURS = {
    "полпервого": 1, "полвторого": 2, "полтретьего": 3, "полчетвертого": 4,
    "полпятого": 5, "полшестого": 6, "полседьмого": 7, "полвосьмого": 8,
    "полдевятого": 9, "полдесятого": 10, "полодиннадцатого": 11, "полдвенадцатого": 12,
}


def parse_alarm_time(context: str, now: datetime | None = None) -> datetime | None:
    """Parses a clock time from Russian or English speech ("в половине восьмого", "7:30", "half past seven", "8 pm")."""
    if not context:
        return None
    now = now or datetime.now()
    text = context.lower().replace("ё", "е")
    hour = minute = None

    # 1. Explicit HH:MM
    colon = re.search(r"\b(\d{1,2})[:.](\d{2})\b", text)
    if colon:
        hour, minute = int(colon.group(1)), int(colon.group(2))

    # 2. Russian compound half-hours ("полвосьмого" -> 7:30)
    if hour is None:
        for word, ordinal_hour in _RU_HALF_HOURS.items():
            if word in text:
                hour = (ordinal_hour - 1) % 12
                minute = 30
                break

    # 3. Russian "в половине восьмого" / "четверть восьмого"
    if hour is None and any(w in text for w in ("половине", "половину", "половина", "четверть")):
        ordinal = app.lang_utils.find_ordinal(text)
        if ordinal and 1 <= ordinal <= 12:
            hour = (ordinal - 1) % 12
            minute = 15 if "четверть" in text else 30

    # 4. Russian "без пятнадцати восемь" / "без четверти восемь"
    if hour is None and re.search(r"\bбез\b", text):
        after_bez = re.split(r"\bбез\b", text, maxsplit=1)[1]
        nums = app.lang_utils.find_num(after_bez)
        if "четверт" in after_bez and nums:
            hour, minute = (nums[0] - 1) % 24, 45
        elif len(nums) >= 2 and 1 <= nums[0] < 60:
            hour, minute = (nums[1] - 1) % 24, 60 - nums[0]

    # 5. English "half past seven", "quarter past seven", "quarter to eight", "ten to eight", "twenty past six"
    if hour is None and re.search(r"\b(past|to)\b", text):
        m_past = re.search(r"\b(half|quarter|\w+)\s+past\s+(.+)", text)
        m_to = re.search(r"\b(quarter|\w+)\s+to\s+(.+)", text)
        if m_past:
            part, rest = m_past.group(1), m_past.group(2)
            hrs = app.lang_utils.find_num(rest)
            if hrs:
                mins = 30 if part == "half" else (15 if part == "quarter" else (app.lang_utils.find_num(part) or [None])[0])
                if mins is not None and 0 <= mins < 60:
                    hour, minute = hrs[0], mins
        elif m_to:
            part, rest = m_to.group(1), m_to.group(2)
            hrs = app.lang_utils.find_num(rest)
            if hrs:
                mins = 15 if part == "quarter" else (app.lang_utils.find_num(part) or [None])[0]
                if mins is not None and 1 <= mins < 60:
                    hour, minute = (hrs[0] - 1) % 24, 60 - mins

    # 6. Plain spoken numbers ("на семь тридцать", "на восемь", "at 7 30", "at 8")
    if hour is None:
        nums = app.lang_utils.find_num(text)
        if nums:
            hour = nums[0]
            minute = nums[1] if len(nums) > 1 else 0

    if hour is None or minute is None or not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None

    # Adjust for AM/PM and Russian day-part markers.
    if re.search(r"\b(pm|p\.m\.|вечера)\b", text) and 1 <= hour <= 11:
        hour += 12
    elif re.search(r"\bдня\b", text) and 1 <= hour <= 5:
        hour += 12
    elif re.search(r"\b(am|a\.m\.|утра|ночи)\b", text) and hour == 12:
        hour = 0

    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


@app.action
def alarm(context="", **_):
    now = datetime.now()
    target = parse_alarm_time(context, now=now)
    if target is None:
        app.say(_t("alarm.no_time"))
        return

    delay = (target - now).total_seconds()
    time_str = f"{target:%H:%M}"
    spoken_time = _format_short_time(target)
    app.show(detail=time_str)
    app.say(_t("alarm.started", time=spoken_time))
    _start_countdown("alarm", delay, target, _t("alarm.finished", time=spoken_time))


@app.action
def alarm_status(**_):
    now = datetime.now()
    _prune_expired(now)
    with _timers_lock:
        alarms = sorted((t for t in _active_timers if t["kind"] == "alarm"), key=lambda t: t["ends_at"])
    if not alarms:
        app.say(_t("alarm.none_active"))
        return
    app.show(detail=", ".join(f"{a['ends_at']:%H:%M}" for a in alarms))
    spoken = [_format_short_time(a["ends_at"]) for a in alarms]
    if len(spoken) == 1:
        app.say(_t("alarm.status_one", time=spoken[0]))
    else:
        app.say(_t("alarm.status_many", count=len(spoken), list=", ".join(spoken)))


@app.action
def alarm_cancel(**_):
    _prune_expired()
    with _timers_lock:
        alarms = [t for t in _active_timers if t["kind"] == "alarm"]
        for a in alarms:
            a["cancel"].set()
            _active_timers.remove(a)
    if not alarms:
        app.say(_t("alarm.none_active"))
        return
    app.say(_t("alarm.cancelled" if len(alarms) == 1 else "alarm.cancelled_many", count=len(alarms)))


@app.action
def stopwatch(command, **_):
    global _stopwatch_started_at
    if command.parameters["way"] == "on":
        _stopwatch_started_at = time.time()
    elif _stopwatch_started_at is None:
        app.say(_t("stopwatch.not_started"))
    else:
        seconds = int(time.time() - _stopwatch_started_at)
        app.show(detail=str(timedelta(seconds=seconds)))
        elapsed = app.lang_utils.seconds_readable(seconds)
        app.say(_t("stopwatch.elapsed", duration=elapsed))
        _stopwatch_started_at = None
