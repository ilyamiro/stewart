"""Shutdown, reboot and suspend."""
import shutil
import subprocess as sp
import threading

from api import app


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("system", key, **kwargs)


def _run(*args):
    sp.run(args, stdout=sp.DEVNULL, stderr=sp.DEVNULL)


def _power(kind: str, command, context: str):
    """kind: 'power_off' or 'power_reload'. Parameter `way`: 'off' (delayed), 'now', anything else cancels."""
    flag, systemd_verb = ("-h", "poweroff") if kind == "power_off" else ("-r", "reboot")
    way = command.parameters["way"]

    if way == "off":
        numbers = app.lang_utils.find_num(context)
        minutes = numbers[0] if numbers else 1
        if numbers:
            app.say(_t(f"{kind}.x_minutes", minutes=app.lang_utils.count(minutes, "minute", accusative=True)))
        else:
            app.say(_t(f"{kind}.one_minute"))
        if shutil.which("shutdown"):
            _run("shutdown", flag, f"+{minutes}")
        elif shutil.which("systemctl"):
            _run("systemctl", systemd_verb)

    elif way == "now":
        app.say(_t(f"{kind}.now"))
        # Serpantinum's scripts also clean up its daemon before going down; the delay lets the answer finish.
        threading.Timer(2.5, _run, ("serpantinum", systemd_verb)).start()

    else:
        app.say(_t(f"{kind}.cancel"))
        if shutil.which("shutdown"):
            _run("shutdown", "-c")


@app.action
def power_off(command, context="", **_):
    _power("power_off", command, context)


@app.action
def power_reload(command, context="", **_):
    _power("power_reload", command, context)


@app.action
def suspend(**_):
    """Serpantinum locks the screen, then suspends."""
    threading.Timer(2.5, _run, ("serpantinum", "suspend")).start()
