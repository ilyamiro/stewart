"""
The diary in Obsidian, see utils/diary.py. What is dictated after "write in the diary" is written as it was said; what
takes understanding goes to the agent, which is told how along with the requests that speak of the diary.
"""
import logging
import re
from datetime import date, datetime

from api import app
from utils import diary

log = logging.getLogger("plugin: diary")

ABOUT = ("дневник", "diary", "journal")
HOW = """The user's diary is in their Obsidian vault. To write in it:
stewart --diary add [--day YYYY-MM-DD] 'TEXT'
It makes the entry of the day as Obsidian does if there is none, or adds a paragraph to it. TEXT is what they want written, in their own words and language, not shortened, corrected or improved: leave out only the order itself ("write in my diary that"). --day only for another day. Never change or delete what is in an entry.
To only make today's entry and open it in Obsidian: stewart --diary open
Then say briefly that it is written."""


def _fails(error: Exception):
    log.error(f"Diary failed: {error}")
    app.say(app.locales.translate("diary", "failed"))


@app.action(accepts=lambda context="", **_: bool((context or "").strip()))
def write_diary(context="", **_):
    try:
        file, _ = diary.add(context)
    except (OSError, ValueError) as e:
        return _fails(e)
    app.show(detail=file.stem)
    app.say(app.locales.translate("diary", "written"))


@app.action
def open_diary(**_):
    try:
        file, created = diary.add()
        diary.open_in_obsidian(file)
    except (OSError, ValueError) as e:
        return _fails(e)
    app.show(detail=file.stem)
    app.say(app.locales.translate("diary", "opened.new" if created else "opened.today"))


@app.agent_notes
def notes(request: str) -> str:
    if not any(word.startswith(ABOUT) for word in re.findall(r"\w+", request.lower())):
        return ""
    made = "made" if diary.path(date.today()).exists() else "not made yet"
    return f"Now: {datetime.now():%A %Y-%m-%d %H:%M}\n{HOW}\nToday's entry: {made}"
