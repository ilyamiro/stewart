"""Upcoming events from a local .ics calendar (path: config plugins.calendar.ics-path)."""
import logging
from datetime import datetime, timedelta
from pathlib import Path

from num2words import num2words

from api import app

log = logging.getLogger("plugin: calendar")

DEFAULT_ICS = "~/.local/share/evolution/calendar/system/calendar.ics"
PERIOD_WORDS = {"week": "week", "tomorrow": "tomorrow", "today": "today",
                "неделя": "week", "завтра": "tomorrow", "сегодня": "today"}


def _read_events(path: Path) -> list:
    from icalendar import Calendar
    try:
        calendar = Calendar.from_ical(path.read_bytes())
    except FileNotFoundError:
        log.warning(f"Calendar file not found: {path}")
        return []
    return [
        {"summary": str(c.get("summary", _t("no_title"))), "start_time": c.get("dtstart").dt}
        for c in calendar.walk() if c.name == "VEVENT"
    ]


def _in_period(start, period: str) -> bool:
    if not isinstance(start, datetime):
        return False
    today = datetime.now().date()
    day = start.date()
    if period == "today":
        return day == today
    if period == "tomorrow":
        return day == today + timedelta(days=1)
    return today <= day <= today + timedelta(days=6 - today.weekday())


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("calendar", key, **kwargs)


def _time_in_words(t: datetime) -> str:
    if (t.hour, t.minute) == (0, 0):
        return _t("time.midnight")
    if (t.hour, t.minute) == (12, 0):
        return _t("time.noon")
    hour = num2words(t.hour, lang=app.lang)
    if t.minute == 0:
        return _t("time.on_the_hour", hour=hour, hours=app.lang_utils.count(t.hour, "hour"))
    minute = num2words(t.minute, lang=app.lang)
    return _t("time.hour_minute", hour=hour, minute=minute if t.minute >= 10 else _t("time.zero") + " " + minute)


def _summary(events: list) -> str:
    if not events:
        return _t("no_events")
    events.sort(key=lambda e: e["start_time"])
    today = datetime.now().date()
    phrases = []
    for i, event in enumerate(events):
        start = event["start_time"]
        days_until = (start.date() - today).days
        when = "today" if days_until == 0 else "tomorrow" if days_until == 1 else "soon" if days_until <= 3 else "later"
        phrase = _t(f"event.{when}", name=event["summary"].lower().capitalize(),
                    day=_t(f"weekday.{start.strftime('%A')}"), at=_time_in_words(start))
        if i > 0:
            phrase = _t("joiner.last" if i == len(events) - 1 else "joiner.next") + " " + phrase
        phrases.append(phrase)
    return " ".join(phrases)


@app.action
def upcoming_events(context="", **_):
    period = next((p for word, p in PERIOD_WORDS.items() if word in context), None)
    if not period:
        return
    path = Path(app.config.get("plugins", {}).get("calendar", {}).get("ics-path", DEFAULT_ICS)).expanduser()
    events = [e for e in _read_events(path) if _in_period(e["start_time"], period)]
    app.say(_summary(events), prosody=90 if app.lang == "ru" else 88)
