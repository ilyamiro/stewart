"""Shutdown, reboot and suspend, carried out once confirmed by voice."""
import shutil
import subprocess as sp
import threading
import time

from api import app

CONFIRMATION_TIME = 30  # seconds to answer, including the question itself

_pending = None  # (kind, way, minutes or None, time asked) awaiting confirmation


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("system", key, **kwargs)


def _run(*args):
    sp.run(args, stdout=sp.DEVNULL, stderr=sp.DEVNULL)


def _power(kind: str, command, context: str):
    """kind: 'power_off' or 'power_reload'. Parameter `way`: 'off' (delayed), 'now', anything else cancels."""
    global _pending
    way = command.parameters["way"]

    if way in ("off", "now"):
        seconds = app.lang_utils.parse_duration(context)
        minutes = max(1, round(seconds / 60)) if seconds else None
        _pending = (kind, way, minutes, time.monotonic())
        return app.Result(_t(f"{kind}.confirm"))
    _pending = None
    if shutil.which("shutdown"):
        _run("shutdown", "-c")
    return app.Result(_t(f"{kind}.cancel"))


@app.action
def power_confirm(**_):
    global _pending
    pending, _pending = _pending, None
    if pending is None or time.monotonic() - pending[3] > CONFIRMATION_TIME:
        return app.Result(_t("nothing_to_confirm"))
    kind, way, minutes, _asked = pending
    if kind == "suspend":
        # Serpantinum locks the screen, then suspends.
        threading.Timer(2.5, _run, ("serpantinum", "suspend")).start()
        return app.Result(_t("suspend.now"))
    flag, systemd_verb = ("-h", "poweroff") if kind == "power_off" else ("-r", "reboot")

    if way == "off":
        if minutes is not None:
            answer = _t(f"{kind}.x_minutes", minutes=app.lang_utils.count(minutes, "minute", accusative=True))
        else:
            minutes = 1
            answer = _t(f"{kind}.one_minute")
        if shutil.which("shutdown"):
            _run("shutdown", flag, f"+{minutes}")
        elif shutil.which("systemctl"):
            _run("systemctl", systemd_verb)
        return app.Result(answer)
    # Serpantinum's scripts also clean up its daemon before going down; the delay lets the answer finish.
    threading.Timer(2.5, _run, ("serpantinum", systemd_verb)).start()
    return app.Result(_t(f"{kind}.now"))


@app.action
def power_off(command, context="", **_):
    return _power("power_off", command, context)


@app.action
def power_reload(command, context="", **_):
    return _power("power_reload", command, context)


@app.action
def suspend(**_):
    global _pending
    _pending = ("suspend", "now", None, time.monotonic())
    return app.Result(_t("suspend.confirm"))
