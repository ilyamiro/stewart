"""Time, date, day-of-week calculation, cancellable timers, alarms and the stopwatch."""
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

from num2words import num2words

from api import app
from api.commands import filler
from utils.constants import BEEP_SOUND
from utils.lang import en, ru

SCHEDULE_KEY = "clock:scheduled"
_POLL_INTERVAL = 1.0  # short wall-clock checks so sleep doesn't delay rings

_stopwatch_started_at = None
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


def _format_short_time(dt: datetime) -> str:
    if dt.minute == 0:
        return app.lang_utils.count(dt.hour, "hour") if app.lang == "ru" else f"{num2words(dt.hour, lang='en')} o'clock"
    minute_words = (num2words(dt.minute, lang=app.lang) if dt.minute >= 10
                    else f"{_t('tell_time.zero')} {num2words(dt.minute, lang=app.lang)}")
    return f"{num2words(dt.hour, lang=app.lang)} {minute_words}"


def _day_label(target: datetime, now: datetime) -> str | None:
    """Spoken day name when `target` is not on `now`'s calendar day, else None."""
    delta = (target.date() - now.date()).days
    if delta == 0:
        return None
    if delta == 1:
        return _t("alarm.day.tomorrow")
    if delta == 2:
        return _t("alarm.day.day_after_tomorrow")
    month = _t(f"tell_date.month.{target.strftime('%B')}")
    day_word = _t(f"tell_date.day.{target.day}")
    return f"{day_word} {month}" if app.lang == "ru" else f"{month} {day_word}"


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


def _resolve_date(month=None, offset=None, context="", today=None) -> date | None:
    """Computes a target date from a month+day/year in context, or a day offset from `today`."""
    today = today or _now().date()
    if offset is not None:
        return today + timedelta(days=int(offset))
    if month is None:
        return None

    m = int(month)
    nums = app.lang_utils.find_num(context)
    explicit_year = next((n for n in nums if n >= 1000), None)
    # Strip 4-digit years before ordinal extraction so "2027 года первое января" still reads day=1.
    without_year = re.sub(r"\b\d{4}\b", " ", context or "")
    ordinal = app.lang_utils.find_ordinal(without_year)
    if ordinal and 1 <= ordinal <= 31:
        day = ordinal
    else:
        non_year = [n for n in nums if 1 <= n <= 31]
        day = non_year[0] if non_year else None
    if day is None:
        return None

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


def _save_scheduled():
    """Persists active timers and alarms to app.runtime (caller holds _timers_lock)."""
    serialized = [
        {
            "id": e["id"],
            "kind": e["kind"],
            "ends_at": e["ends_at"].isoformat(),
            "label": e["label"],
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
    app.say_sync(entry["finish_text"])
    for _ in range(6):
        app.play_sound(str(BEEP_SOUND))


def _tick(now: datetime | None = None) -> list[dict]:
    """Fires every scheduled timer/alarm whose wall-clock deadline has passed."""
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
    for entry in due:
        _ring(entry)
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


def _schedule_entry(kind: str, ends_at: datetime, label: str, finish_text: str, missed_text: str) -> dict:
    entry = {
        "id": str(uuid.uuid4()),
        "kind": kind,
        "ends_at": ends_at,
        "label": label,
        "finish_text": finish_text,
        "missed_text": missed_text,
    }
    with _timers_lock:
        _active_timers.append(entry)
        _save_scheduled()
        _ensure_scheduler()
        _scheduler_wake.set()
    return entry


@app.on_start
def restore_scheduled():
    """Restores persisted timers/alarms on startup; announces missed ones once without ringing."""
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
            "kind": item.get("kind", "alarm"),
            "ends_at": ends_at,
            "label": item.get("label", ""),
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


@app.action
def timer(context="", **_):
    total = _parse_duration(context)
    if not total:
        app.say(_t("timer.no_duration"))
        return

    now = _now()
    app.show(detail=str(timedelta(seconds=total)))
    readable = app.lang_utils.seconds_readable(total, accusative=True)
    app.say(_t("timer.started", duration=readable))
    _schedule_entry(
        "timer",
        now + timedelta(seconds=total),
        readable,
        _t("timer.finished", duration=readable),
        _t("timer.missed", duration=readable),
    )


@app.action
def timer_status(**_):
    now = _now()
    with _timers_lock:
        timers = sorted((t for t in _active_timers if t["kind"] == "timer" and t["ends_at"] > now),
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
        timers = [t for t in _active_timers if t["kind"] == "timer"]
        if timers:
            _active_timers[:] = [t for t in _active_timers if t["kind"] != "timer"]
            _save_scheduled()
            _scheduler_wake.set()
    if not timers:
        app.say(_t("timer.none_active"))
        return
    app.say(_t("timer.cancelled" if len(timers) == 1 else "timer.cancelled_many", count=len(timers)))


_RU_HALF_HOURS = {
    "полпервого": 1, "полвторого": 2, "полтретьего": 3, "полчетвертого": 4,
    "полпятого": 5, "полшестого": 6, "полседьмого": 7, "полвосьмого": 8,
    "полдевятого": 9, "полдесятого": 10, "полодиннадцатого": 11, "полдвенадцатого": 12,
}
_RU_HOUR_WORDS = {"час", "часа", "часов"}
_RU_MIN_WORDS = {"минута", "минуту", "минуты", "минут"}
_EN_HOUR_WORDS = {"hour", "hours", "hr", "hrs"}
_EN_MIN_WORDS = {"minute", "minutes", "min", "mins"}
_ALARM_FILLERS = {
    "на", "в", "во", "к", "ко", "ровно", "пожалуйста", "мне", "меня",
    "at", "for", "on", "the", "a", "an", "please", "sharp", "o'clock", "oclock", "me",
}
_RU_DAY_PARTS = {
    "утра": "am", "утром": "am",
    "дня": "day", "днем": "day",
    "вечера": "pm", "вечером": "pm",
    "ночи": "night", "ночью": "night",
}
_EN_DAY_PARTS = {
    "am": "am", "a.m": "am", "morning": "am",
    "pm": "pm", "p.m": "pm", "evening": "pm",
    "afternoon": "day", "night": "night",
}


def _whole_cardinal(tokens: list[str], lang: str) -> int | None:
    """Parses `tokens` as a single cardinal number only if every token is part of that number."""
    if not tokens:
        return None
    if lang == "ru":
        if not all(t.isdigit() or ru._cardinal_value(t) is not None for t in tokens):
            return None
        nums = ru.find_num(" ".join(tokens))
    else:
        if not all(t.isdigit() or t in en._WORD_NUMBERS or t in ("hundred", "and") for t in tokens):
            return None
        nums = en.find_num(" ".join(tokens))
    return nums[0] if len(nums) == 1 else None


def _whole_hour_target(tokens: list[str], lang: str) -> int | None:
    """Parses a target hour ("восемь", "час" -> 1, "noon" -> 12, "midnight" -> 0)."""
    if lang == "ru" and tokens == ["час"]:
        return 1
    if lang == "ru" and tokens == ["полдень"]:
        return 12
    if lang == "ru" and tokens == ["полночь"]:
        return 0
    if lang == "en" and tokens in (["noon"], ["midday"]):
        return 12
    if lang == "en" and tokens == ["midnight"]:
        return 0
    return _whole_cardinal(tokens, lang)


def _whole_ru_ordinal(tokens: list[str]) -> int | None:
    """Parses a single Russian ordinal 1..12 ("восьмого" -> 8, "первого" -> 1)."""
    if len(tokens) != 1:
        return None
    val = ru._ordinal_value(tokens[0])
    return val if val is not None and 1 <= val <= 12 else None


def _parse_plain_hm(tokens: list[str], lang: str) -> tuple[int, int] | None:
    """Parses `<hour> [hour_unit] [<minute> [min_unit]]` consuming every token."""
    if not tokens:
        return None
    hour_words = _RU_HOUR_WORDS if lang == "ru" else _EN_HOUR_WORDS
    min_words = _RU_MIN_WORDS if lang == "ru" else _EN_MIN_WORDS

    # Russian "час" / "час тридцать" / "час пятнадцать минут"
    if lang == "ru" and tokens[0] == "час":
        if len(tokens) == 1:
            return 1, 0
        rest = tokens[1:]
        if rest[-1] in min_words:
            rest = rest[:-1]
        mins = _whole_cardinal(rest, "ru")
        return (1, mins) if mins is not None else None

    # Split on explicit hour unit word if present: "<hour> часов [<min> [минут]]"
    for i, tok in enumerate(tokens):
        if tok in hour_words:
            h = _whole_cardinal(tokens[:i], lang)
            if h is None:
                return None
            rest = tokens[i + 1:]
            if not rest:
                return h, 0
            if rest[-1] in min_words:
                rest = rest[:-1]
            if rest and rest[0] in ("ноль", "нуль", "oh", "zero") and len(rest) == 2:
                m = _whole_cardinal(rest[1:], lang)
                return (h, m) if m is not None and m < 10 else None
            m = _whole_cardinal(rest, lang)
            return (h, m) if m is not None else None

    # Reject stray minute unit without an hour before it (e.g. "десять минут").
    if any(t in min_words for t in tokens):
        return None

    # Single cardinal hour ("семь", "20")
    single = _whole_cardinal(tokens, lang)
    if single is not None:
        return single, 0

    # Two numbers: "<hour> <minute>" ("семь тридцать", "семь ноль пять", "7 30", "seven oh five")
    for split in range(1, len(tokens)):
        h = _whole_cardinal(tokens[:split], lang)
        if h is None:
            continue
        rest = tokens[split:]
        if rest[0] in ("ноль", "нуль", "oh", "zero") and len(rest) == 2:
            m = _whole_cardinal(rest[1:], lang)
            if m is not None and m < 10:
                return h, m
        m = _whole_cardinal(rest, lang)
        if m is not None:
            return h, m
    return None


def parse_alarm_time(context: str, now: datetime | None = None, lang: str | None = None) -> datetime | None:
    """
    Strictly parses an alarm time in Russian or English. Every non-filler word must be accounted for;
    if any meaningful word is left over, returns None rather than guessing.
    """
    if not context or not context.strip():
        return None
    now = now or _now()
    lang = lang or app.lang
    helpers = ru if lang == "ru" else en
    raw = context.lower().replace("ё", "е")
    tokens = re.findall(r"\d{1,2}[:.]\d{2}|a\.m\.|p\.m\.|[а-яёa-z]+|\d+", raw)
    tokens = [t.rstrip(".") for t in tokens if t]
    if not tokens:
        return None

    # Strip leading polite/pronoun fillers ("мне", "меня", "пожалуйста", "me")
    while tokens and tokens[0] in ("мне", "меня", "пожалуйста", "me", "please"):
        tokens.pop(0)
    if not tokens:
        return None

    # 1. Relative duration: "через час", "через полчаса", "in an hour", "in 30 minutes"
    if tokens[0] in ("через", "in") and not any(t in ("morning", "afternoon", "evening", "night") for t in tokens[1:]):
        rest = tokens[1:]
        if not rest:
            return None
        if not all(helpers.is_quantity(t, "duration") or t in ("и", "с", "and", "a", "an") for t in rest):
            return None
        secs = helpers.parse_duration(" ".join(rest))
        if secs <= 0:
            return None
        return (now + timedelta(seconds=secs)).replace(second=0, microsecond=0) if secs >= 60 else now + timedelta(seconds=secs)

    # 2. Extract optional day offset ("сегодня"/"завтра"/"послезавтра", "today"/"tomorrow"/"day after tomorrow")
    day_offset = None
    cleaned = []
    i = 0
    while i < len(tokens):
        if tokens[i:i + 3] == ["day", "after", "tomorrow"]:
            if day_offset is not None:
                return None
            day_offset = 2
            i += 3
            continue
        if tokens[i] in ("сегодня", "today"):
            if day_offset is not None:
                return None
            day_offset = 0
            i += 1
            continue
        if tokens[i] in ("завтра", "tomorrow"):
            if day_offset is not None:
                return None
            day_offset = 1
            i += 1
            continue
        if tokens[i] == "послезавтра":
            if day_offset is not None:
                return None
            day_offset = 2
            i += 1
            continue
        cleaned.append(tokens[i])
        i += 1

    # 3. Extract optional day-part ("утра"/"дня"/"вечера"/"ночи", "am"/"pm", "in the morning/evening/afternoon", "at night")
    day_part = None
    day_parts = _RU_DAY_PARTS if lang == "ru" else _EN_DAY_PARTS
    rem = []
    i = 0
    while i < len(cleaned):
        if lang == "en" and cleaned[i:i + 2] == ["in", "the"] and i + 2 < len(cleaned) and cleaned[i + 2] in day_parts:
            if day_part is not None:
                return None
            day_part = day_parts[cleaned[i + 2]]
            i += 3
            continue
        if cleaned[i] in day_parts:
            if day_part is not None:
                return None
            day_part = day_parts[cleaned[i]]
            i += 1
            continue
        rem.append(cleaned[i])
        i += 1

    # Strip prepositions/fillers that carry no clock semantics (keeping "без", "past", "to").
    rem = [t for t in rem if t not in _ALARM_FILLERS]
    if not rem:
        return None

    hour = minute = None

    # 4a. Named clock times
    if rem in (["полдень"], ["noon"], ["midday"]):
        if day_part is not None:
            return None
        hour, minute = 12, 0
    elif rem in (["полночь"], ["midnight"]):
        if day_part is not None:
            return None
        hour, minute = 0, 0
    # 4b. Explicit HH:MM
    elif len(rem) == 1 and re.fullmatch(r"\d{1,2}[:.]\d{2}", rem[0]):
        h_s, m_s = re.split(r"[:.]", rem[0])
        hour, minute = int(h_s), int(m_s)
    # 4c. Russian compound half-hours ("полвосьмого")
    elif lang == "ru" and len(rem) == 1 and rem[0] in _RU_HALF_HOURS:
        hour, minute = (_RU_HALF_HOURS[rem[0]] - 1) % 12, 30
    # 4d. Russian "в половине восьмого" / "четверть восьмого"
    elif lang == "ru" and rem[0] in ("половине", "половину", "половина", "четверть"):
        ord_h = _whole_ru_ordinal(rem[1:])
        if ord_h is not None:
            hour = (ord_h - 1) % 12
            minute = 15 if rem[0] == "четверть" else 30
    # 4e. Russian "<min> минут <ordinal_hour>" ("десять минут восьмого" -> 7:10)
    elif lang == "ru" and len(rem) >= 3 and any(t in _RU_MIN_WORDS for t in rem[1:-1]):
        min_idx = next(idx for idx in range(1, len(rem) - 1) if rem[idx] in _RU_MIN_WORDS)
        mins = _whole_cardinal(rem[:min_idx], "ru")
        ord_h = _whole_ru_ordinal(rem[min_idx + 1:])
        if mins is not None and 1 <= mins < 60 and ord_h is not None:
            hour = (ord_h - 1) % 12
            minute = mins
    # 4f. Russian "без <min> [минут] <hour>" / "без четверти <hour>"
    elif lang == "ru" and rem[0] == "без" and len(rem) >= 3:
        tail = rem[1:]
        if tail[0] in ("четверти", "четверть"):
            h = _whole_hour_target(tail[1:], "ru")
            if h is not None and 0 <= h <= 23:
                hour, minute = (h - 1) % 24, 45
        else:
            # Find split between minutes and target hour (optional minute unit between them).
            for split in range(1, len(tail)):
                left = tail[:split]
                right = tail[split:]
                if right and right[0] in _RU_MIN_WORDS:
                    right = right[1:]
                mins = _whole_cardinal(left, "ru")
                h = _whole_hour_target(right, "ru")
                if mins is not None and 1 <= mins < 60 and h is not None and 0 <= h <= 23:
                    hour, minute = (h - 1) % 24, 60 - mins
                    break
    # 4g. English "<min|half|quarter> past <hour>" and "<min|quarter> to <hour>"
    elif lang == "en" and ("past" in rem or "to" in rem):
        sep = "past" if "past" in rem else "to"
        idx = rem.index(sep)
        left, right = rem[:idx], rem[idx + 1:]
        if left and left[-1] in _EN_MIN_WORDS:
            left = left[:-1]
        if left == ["half"] and sep == "past":
            mins = 30
        elif left == ["quarter"]:
            mins = 15
        else:
            mins = _whole_cardinal(left, "en")
        h = _whole_hour_target(right, "en")
        if mins is not None and h is not None and 0 <= h <= 23:
            if sep == "past" and 0 <= mins < 60:
                hour, minute = h, mins
            elif sep == "to" and 1 <= mins < 60:
                hour, minute = (h - 1) % 24, 60 - mins
    # 4h. Plain numeric "<hour> [часов] [<minute> [минут]]"
    else:
        parsed = _parse_plain_hm(rem, lang)
        if parsed is not None:
            hour, minute = parsed

    if hour is None or minute is None or not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None

    # Apply day-part adjustments
    if day_part == "pm":
        if 1 <= hour <= 11:
            hour += 12
    elif day_part == "day":
        if 1 <= hour <= 5:
            hour += 12
        elif hour == 0:
            hour = 12
    elif day_part == "am":
        if hour == 12:
            hour = 0
    elif day_part == "night":
        if hour == 12:
            hour = 0
        elif hour in (10, 11):
            hour += 12

    if day_offset is not None:
        target = (now + timedelta(days=day_offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        return None if day_offset == 0 and target <= now else target

    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def _can_set_alarm(command=None, context="", text="", lang=None, **_) -> bool:
    candidate = context
    if not candidate and text and command is not None:
        kw_set = set(command.keywords) | {s for syns in command.synonyms.values() for s in syns}
        words = [w for w in text.split() if w.lower().strip(",.!?;:") not in kw_set and not filler(w.lower())]
        candidate = " ".join(words)
    return parse_alarm_time(candidate, lang=lang) is not None


@app.action(accepts=_can_set_alarm)
def alarm(context="", **_):
    now = _now()
    target = parse_alarm_time(context, now=now, lang=app.lang)
    if target is None:
        app.say(_t("alarm.no_time"))
        return

    time_str = f"{target:%H:%M}"
    spoken_time = _format_short_time(target)
    day = _day_label(target, now)
    app.show(detail=f"{target:%Y-%m-%d %H:%M}" if day else time_str)
    if day:
        app.say(_t("alarm.started_day", day=day, time=spoken_time))
    else:
        app.say(_t("alarm.started", time=spoken_time))
    _schedule_entry(
        "alarm",
        target,
        spoken_time,
        _t("alarm.finished", time=spoken_time),
        _t("alarm.missed", time=spoken_time),
    )


@app.action
def alarm_status(**_):
    now = _now()
    with _timers_lock:
        alarms = sorted((t for t in _active_timers if t["kind"] == "alarm" and t["ends_at"] > now),
                        key=lambda t: t["ends_at"])
    if not alarms:
        app.say(_t("alarm.none_active"))
        return
    app.show(detail=", ".join(f"{a['ends_at']:%H:%M}" for a in alarms))
    spoken = []
    for a in alarms:
        t_str = _format_short_time(a["ends_at"])
        day = _day_label(a["ends_at"], now)
        spoken.append(f"{day} {t_str}" if day else t_str)
    if len(spoken) == 1:
        app.say(_t("alarm.status_one", time=spoken[0]))
    else:
        app.say(_t("alarm.status_many", count=len(spoken), list=", ".join(spoken)))


@app.action
def alarm_cancel(**_):
    with _timers_lock:
        alarms = [t for t in _active_timers if t["kind"] == "alarm"]
        if alarms:
            _active_timers[:] = [t for t in _active_timers if t["kind"] != "alarm"]
            _save_scheduled()
            _scheduler_wake.set()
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
