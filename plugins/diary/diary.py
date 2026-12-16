"""
The user's diary in their Obsidian vault: `stewart --diary`, which is how the agent writes in it, and what the voice
commands of the diary plugin use.

An entry is made as Obsidian makes it when the user clicks "new diary entry": from the vault's own template,
Templates/Diary.md, which Templater fills in for a note created in Diary/<year>/, named by its date (DD.MM.YYYY). The
template is read each time, so that a change to it is followed. Anything in it that only Obsidian can do is refused
rather than left unfilled. Per the vault's rules the entries are not linked from Diary/Contents.md, which is dynamic.
"""
import re
import subprocess
from datetime import date
from pathlib import Path
from urllib.parse import quote

VAULT = Path.home() / "Life" / "Obsidian"
TEMPLATE = "Templates/Diary.md"
USAGE = """stewart --diary add [--day YYYY-MM-DD] 'TEXT'
stewart --diary open [--day YYYY-MM-DD]"""

CURSOR = "\0"


def path(day: date) -> Path:
    return VAULT / "Diary" / f"{day:%Y}" / f"{day:%d.%m.%Y}.md"


def _moment(pattern: str, day: date) -> str:
    """A date in the format of Templater's tp.date.now (moment.js), as far as the template needs it."""
    parts = {"YYYY": f"{day:%Y}", "MM": f"{day:%m}", "DD": f"{day:%d}"}
    if re.search(r"[A-Za-z]", re.sub("|".join(parts), "", pattern)):
        raise ValueError(f"the diary template uses the date format {pattern}, which is not known here")
    return re.sub("|".join(parts), lambda token: parts[token[0]], pattern)


def _render(template: str, day: date, text: str) -> str:
    # What it does in a `<%* ... -%>` block is renaming the note to its date: it is named so already.
    template = re.sub(r"<%\*.*?-%>\n?", "", template, flags=re.DOTALL)
    template = re.sub(r"<%\s*tp\.file\.cursor\(\)\s*%>", CURSOR, template)
    template = re.sub(r"""<%[^%]*?tp\.date\.now\(\s*["'](.+?)["']\s*\)[^%]*?%>""",
                      lambda tag: _moment(tag[1], day), template)
    if "<%" in template:
        raise ValueError("the diary template has more than the date and the cursor, which only Obsidian can fill in")
    return template.replace(CURSOR, text) if CURSOR in template else template.rstrip("\n") + "\n\n" + text + "\n"


def _write(file: Path, content: str):
    """Atomically, and never an empty file for Templater to fill in again while Obsidian is open."""
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(f".{file.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(file)


def add(text: str = "", day: date | None = None) -> tuple:
    """Makes the entry of `day` (today) if there is none, and adds `text` to it as a paragraph; (file, whether it is new)."""
    day = day or date.today()
    text = text.strip()
    if not (VAULT / ".obsidian").is_dir():
        raise OSError(f"no Obsidian vault at {VAULT}")
    file = path(day)
    if not file.exists():
        _write(file, _render((VAULT / TEMPLATE).read_text(encoding="utf-8"), day, text))
        return file, True
    if text:
        existing = file.read_text(encoding="utf-8")
        head = re.match(r"---\n.*?\n---\n", existing, flags=re.DOTALL)
        head = head[0] if head else ""
        if existing[len(head):].strip():
            _write(file, existing.rstrip("\n") + "\n\n" + text + "\n")
        else:
            _write(file, head + "\n" + text + "\n")
    return file, False


def open_in_obsidian(file: Path):
    subprocess.Popen(["xdg-open", f"obsidian://open?path={quote(str(file))}"], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(arguments: list) -> dict:
    """`stewart --diary ARGUMENTS`"""
    command, *rest = arguments or [""]
    day = None
    if len(rest) >= 2 and rest[0] == "--day":
        day, rest = date.fromisoformat(rest[1]), rest[2:]
    if command == "add" and len(rest) == 1 and rest[0].strip():
        file, created = add(rest[0], day)
    elif command == "open" and not rest:
        file, created = add("", day)
        open_in_obsidian(file)
    else:
        raise ValueError(USAGE)
    return {"entry": str(file.relative_to(VAULT)), "made_now": created}
