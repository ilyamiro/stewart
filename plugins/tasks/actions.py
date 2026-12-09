"""Taskwarrior tasks."""
import json
import subprocess
from datetime import datetime, timezone

from num2words import num2words

from api import app


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("tasks", key, **kwargs)


def time_left(due_time: str) -> str:
    if not due_time:
        return ""
    due = datetime.strptime(due_time, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    seconds_left = (due - datetime.now(timezone.utc)).total_seconds()
    is_past = seconds_left < 0
    seconds_left = abs(seconds_left)

    days, rest = divmod(int(seconds_left), 24 * 3600)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    for value, unit in ((days, "day"), (hours, "hour"), (minutes, "minute")):
        if value > 0:
            amount = app.lang_utils.count(value, unit, accusative=True)
            return _t("due.past" if is_past else "due.future", amount=amount)
    return _t("due.now")


def fetch_tasks():
    result = subprocess.run(["task", "export"], capture_output=True, text=True)
    if result.returncode == 0:
        return [task for task in json.loads(result.stdout) if task.get("id") != 0]
    return []


@app.action
def tell_task(**_):
    tasks = fetch_tasks()
    if not tasks:
        app.say(_t("none"))
        return
    parts = [_t("list_intro")]
    for n, task in enumerate(tasks, start=1):
        parts.append(f"{num2words(n, lang=app.lang)}. {app.lang_utils.normalize(task.get('description'))} "
                     f"{time_left(task.get('due'))}".strip())
    app.say(". ".join(parts))


@app.action
def count_task(**_):
    tasks = fetch_tasks()
    if not tasks:
        app.say(_t("none"))
    else:
        app.say(_t("count", tasks=app.lang_utils.count(len(tasks), "task")))
