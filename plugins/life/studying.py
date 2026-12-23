"""
The study session: `stewart --study`, which is how the agent keeps the time of what the user studies, breaks left out.

One session is of one subject. While it runs it is in a file; once it ends, or another subject begins, it goes into the
study log of the hub (`life study plan session`), which is what "how long did I study" is answered from.
"""
import argparse
import json
import os
import subprocess
from datetime import datetime, timedelta

from utils.constants import USER_STATE_DIR

FILE = USER_STATE_DIR / "study.json"
USAGE = """stewart --study start SUBJECT ['WHAT'] [--at HH:MM]   (another subject ends the last one; the same goes on after a break)
stewart --study break|resume [--at HH:MM]
stewart --study stop ['WHAT WAS DONE'] [--at HH:MM]
stewart --study status"""
LONGEST = timedelta(hours=5)  # without a break: the end was forgotten. After a break as long it is another session


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _hub(*args) -> str:
    try:
        ended = subprocess.run(["life", *args], capture_output=True, stdin=subprocess.DEVNULL, text=True, timeout=30)
    except subprocess.TimeoutExpired as e:
        raise ValueError(f"life {args[0]} took too long") from e
    if ended.returncode:
        raise ValueError((ended.stderr or ended.stdout).strip())
    return ended.stdout.strip()


def current() -> dict | None:
    """The session: its subject, what is studied, and its spans, each [start, end], the last end None unless on a break."""
    try:
        session = json.loads(FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    session["spans"] = [[at and datetime.fromisoformat(at) for at in span] for span in session["spans"]]
    return session


def _keep(session: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    new = FILE.with_suffix(".new")
    new.write_text(json.dumps(session, ensure_ascii=False, default=datetime.isoformat), encoding="utf-8")
    os.replace(new, FILE)


def _studied(session: dict) -> int:
    """Its minutes so far."""
    return round(sum(((end or _now()) - start).total_seconds() for start, end in session["spans"]) / 60)


def unlogged(session: dict) -> int:
    """Its minutes that nothing else has logged meanwhile, as an agent the user studies with does."""
    start, end = session["spans"][0][0], session["spans"][-1][1] or _now()
    logged = json.loads(_hub("log", "query", "--kind", "study", "--start", f"{start:%Y-%m-%d %H:%M}",
                             "--end", f"{end:%Y-%m-%d %H:%M:%S}"))["entries"]
    return max(0, _studied(session) - sum((entry["data"] or {}).get("minutes", 0) for entry in logged
                                          if session["subject"] in (entry["data"] or {}).get("subjects", ())))


def _clock(at: datetime) -> str:
    return f"{at:%H:%M}" if at.date() == _now().date() else f"{at:%Y-%m-%d %H:%M}"


def status() -> str:
    session = current()
    if not session:
        return "No study session is running."
    start, end = session["spans"][-1]
    what = session["subject"] + (f" ({session['what']})" if session["what"] else "")
    return (f"Study session: {what}, {_studied(session)} min without breaks since {_clock(session['spans'][0][0])}, "
            + (f"on a break since {_clock(end)}." if end else f"running since {_clock(start)}."))


def _pause(session: dict, at: datetime | None):
    """Ends the span that runs, if one does."""
    start, end = session["spans"][-1]
    if end:
        return
    if not at and _now() - start > LONGEST:
        raise ValueError(f"It has been running since {_clock(start)}, so its end was probably forgotten. Ask the user when "
                         "they stopped studying, then: stewart --study stop --at HH:MM")
    at = at or _now()
    if at < start:
        raise ValueError(f"It has only been running since {_clock(start)}")
    session["spans"][-1][1] = at


def _finish(session: dict, at: datetime | None) -> str:
    """Ends the session and logs it. It is kept if that fails."""
    _pause(session, at)
    first, last = session["spans"][0][0], session["spans"][-1][1]
    subject, minutes, studied = session["subject"], unlogged(session), _studied(session)
    note = f"{session['what']} ({_clock(first)}-{last:%H:%M})".strip()
    if minutes and last.date() == _now().date():
        said = _hub("study", "plan", "session", subject, str(minutes), note)
        if not said.startswith("Logged"):
            raise ValueError(said)
    elif minutes:  # the study plan logs for today only
        _hub("log", "add", "--kind", "study", "--text", f"{subject}: {minutes} min study session, {note}", "--data",
             json.dumps({"subjects": [subject], "minutes": minutes}), "--ts", f"{last:%Y-%m-%d %H:%M}")
    FILE.unlink()
    already = f", {studied - minutes} of them were logged already" if studied > minutes else ""
    return f"Ended {subject}: studied {studied} min, logged{already}." if studied else f"Ended {subject}: under a minute, not logged."


def _start(subject: str, what: str, at: datetime | None) -> str:
    session, said = current(), []
    if session:
        start, end = session["spans"][-1]
        if session["subject"] == subject and not (end and (at or _now()) - end > LONGEST):
            if end:
                if at and at < end:
                    raise ValueError(f"The break only began at {_clock(end)}")
                session["spans"].append([at or _now(), None])
            elif _now() - start > LONGEST:
                _pause(session, None)  # says that its end was forgotten
            elif at:  # it began at another time than was thought
                if len(session["spans"]) > 1 and at < session["spans"][-2][1]:
                    raise ValueError(f"The last break only began at {_clock(session['spans'][-2][1])}")
                session["spans"][-1][0] = at
            session["what"] = what or session["what"]
            _keep(session)
            return status()
    # Before the last one ends: a subject the hub does not know could not be logged.
    if _hub("study", "plan", "status", subject).startswith("Commands:"):
        raise ValueError(f"There is no subject '{subject}'")
    if session:
        said.append(_finish(session, None if session["spans"][-1][1] else at))
    _keep({"subject": subject, "what": what, "spans": [[at or _now(), None]]})
    return " ".join([*said, status()])


def _at(text: str) -> datetime:
    """The last time it was HH:MM."""
    now = _now()
    at = datetime.combine(now.date(), datetime.strptime(text, "%H:%M").time())
    return at if at <= now else at - timedelta(days=1)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(f"{message}\n{USAGE}")


def run(arguments: list) -> str:
    parser = _Parser(add_help=False)
    parser.add_argument("do", choices=("start", "break", "resume", "stop", "status"))
    parser.add_argument("words", nargs="*")
    parser.add_argument("--at", type=_at)
    asked = parser.parse_intermixed_args(arguments)
    if asked.do == "status":
        return status()
    if asked.do == "start":
        if not asked.words:
            raise ValueError(USAGE)
        return _start(asked.words[0].lower(), " ".join(asked.words[1:]), asked.at)
    session = current()
    if not session:
        raise ValueError("No study session is running")
    if asked.do == "resume":
        return _start(session["subject"], session["what"], asked.at)
    if asked.do == "break":
        if asked.at:
            session["spans"][-1][1] = None  # on a break already, it began at another time than was thought
        _pause(session, asked.at)
        _keep(session)
        return status()
    session["what"] = " ".join(asked.words) or session["what"]
    return _finish(session, asked.at)
