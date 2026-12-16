"""
The diary in Obsidian, see diary.py. What is dictated after "write in the diary" is written as it was said; what
takes understanding goes to the agent, which is told how along with the requests that speak of the diary.
"""
import logging
from datetime import date, datetime

from api import app
from . import diary

log = logging.getLogger("plugin: diary")

ABOUT = ("дневник", "diary", "journal")
HOW = """The user's diary is in their Obsidian vault. To write in it:
stewart --diary add [--day YYYY-MM-DD] 'TEXT'
It makes the entry of the day as Obsidian does if there is none, or adds a paragraph to it. TEXT is what they want written, in their own words and language, not shortened, corrected or improved: leave out only the order itself ("write in my diary that"). --day only for another day. Never change or delete what is in an entry.
To only make today's entry and open it in Obsidian: stewart --diary open
Then say briefly that it is written."""


def _failure(error: Exception) -> Exception:
    log.error(f"Diary failed: {error}")
    return app.Failure(app.locales.translate("diary", "failed"))


@app.action(accepts=lambda context="", **_: bool((context or "").strip()))
def write_diary(context="", **_):
    try:
        file, _ = diary.add(context)
    except (OSError, ValueError) as e:
        raise _failure(e) from e
    return app.Result(app.locales.translate("diary", "written"), detail=file.stem)


@app.action
def open_diary(**_):
    try:
        file, created = diary.add()
        diary.open_in_obsidian(file)
    except (OSError, ValueError) as e:
        raise _failure(e) from e
    return app.Result(app.locales.translate("diary", "opened.new" if created else "opened.today"), detail=file.stem)


@app.agent_notes(about=ABOUT)
def notes(request: str) -> str:
    made = "made" if diary.path(date.today()).exists() else "not made yet"
    return f"Now: {datetime.now():%A %Y-%m-%d %H:%M}\n{HOW}\nToday's entry: {made}"
