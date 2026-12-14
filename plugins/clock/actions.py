"""Time, date, timers and the stopwatch."""
import re
import threading
import time
from datetime import datetime, timedelta

from num2words import num2words

from api import app
from utils.constants import BEEP_SOUND

_stopwatch_started_at = None


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("clock", key, **kwargs)


@app.action
def tell_time(**_):
    now = datetime.now()
    app.show(detail=f"{now:%H:%M}")
    if now.minute == 0:
        app.say(_t("tell_time_on_the_hour", hour_words=num2words(now.hour, lang=app.lang),
                   hours=app.lang_utils.count(now.hour, "hour")))
        return
    app.say(_t("tell_time.variants",
               hour_words=num2words(now.hour, lang=app.lang),
               minute_words=(num2words(now.minute, lang=app.lang) if now.minute >= 10
                             else f"{_t('tell_time.zero')} {num2words(now.minute, lang=app.lang)}"),
               hours=app.lang_utils.count(now.hour, "hour"),
               minutes=app.lang_utils.count(now.minute, "minute")))


@app.action
def tell_day(**_):
    app.show(detail=f"{datetime.now():%A, %-d %B}")
    day = _t(f"tell_day.mapping.{datetime.now().strftime('%A')}")
    app.say(_t("tell_day.variants", day_of_week=day))


@app.action
def tell_month(**_):
    app.show(detail=f"{datetime.now():%B}")
    month = _t(f"tell_month.mapping.{datetime.now().strftime('%B')}")
    app.say(_t("tell_month.variants", month=month))


def _parse_duration(context: str) -> int:
    """Seconds described by e.g. "1 hour 20 minutes" / "30 seconds"; a number without a unit is minutes."""
    values = app.lang_utils.find_num(context)
    lowered = context.lower()
    hours = minutes = seconds = 0
    if re.search(r"\b(hour|час)", lowered):
        hours = values[0]
    if re.search(r"\b(minute|минут)", lowered):
        minutes = values[1] if hours and len(values) > 1 else (values[0] if not hours else 0)
    if re.search(r"\b(second|секунд)", lowered):
        seconds = values[-1] if (hours or minutes) and len(values) > 1 else (values[0] if not (hours or minutes) else 0)
    if values and not re.search(r"\b(hour|час|minute|минут|second|секунд)", lowered):
        minutes = values[0]
    return hours * 3600 + minutes * 60 + seconds


@app.action
def timer(context="", **_):
    total = _parse_duration(context) if app.lang_utils.find_num(context) else 0
    if not total:
        app.say(_t("timer.no_duration"))
        return

    app.show(detail=str(timedelta(seconds=total)))
    app.say(_t("timer.started", duration=app.lang_utils.seconds_readable(total, accusative=True)))

    def countdown():
        time.sleep(total)
        app.say_sync(_t("timer.finished", duration=app.lang_utils.seconds_readable(total, accusative=True)))
        for _ in range(6):
            app.play_sound(str(BEEP_SOUND))

    threading.Thread(target=countdown, daemon=True, name="timer").start()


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
