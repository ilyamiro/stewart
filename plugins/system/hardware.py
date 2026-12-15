"""Screen brightness and keyboard backlight."""
import logging
import random
import shutil
import subprocess as sp
from pathlib import Path

from api import app
from utils.levels import parse_level_change

log = logging.getLogger("plugin: system")


def _set_brightness(percent: int) -> bool:
    # Serpantinum drives the laptop backlight, or external monitors over DDC.
    return bool(app.desktop.run_serp("brightness", "set", str(max(0, min(100, percent)))))


@app.action
def brightness(command, context="", **_):
    """Parameter `command`: set / up / down. Context may hold a number, "max", "min", "half", "to N" or "by N"."""
    text = str(context or command.parameters.get("context") or "")
    mode, num = parse_level_change(command.parameters.get("command", "set"), text, app.lang_utils)

    if mode == "set" and num is None:
        current = app.desktop.serp_output("brightness", "get")
        if current.isdigit():
            app.show(detail=f"{current}%")
            app.say(app.locales.translate("system", "brightness.level",
                                          percent=app.lang_utils.count(int(current), "percent")))
        else:
            app.say(app.locales.translate("system", "brightness.unavailable"))
        return

    if mode == "set":
        app.show(detail=f"{num}%")
        ok = _set_brightness(num)
    else:
        current = app.desktop.serp_output("brightness", "get")
        if not current.isdigit():  # -1 when there is nothing to read
            log.error(f"Could not read the brightness from Serpantinum: {current!r}")
            app.say(app.locales.translate("system", "brightness.unavailable"))
            return
        target = int(current) + num if mode == "up" else int(current) - num
        app.show(detail=f"+{num}%" if mode == "up" else f"−{num}%")
        ok = _set_brightness(target)

    if not ok:
        app.say(app.locales.translate("system", "brightness.unavailable"))
    elif command.responses:
        app.say(random.choice(command.responses))


@app.action
def backlight(command, **_):
    on = command.parameters.get("way", "on") == "on"

    if shutil.which("brightnessctl"):
        result = sp.run(["brightnessctl", "--device=*kbd_backlight*", "set", "100%" if on else "0%"],
                        stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        if result.returncode == 0:
            return

    leds = Path("/sys/class/leds")
    for led in (leds.iterdir() if leds.exists() else []):
        if "kbd_backlight" not in led.name:
            continue
        max_file = led / "max_brightness"
        value = (max_file.read_text().strip() if max_file.exists() else "3") if on else "0"
        try:
            (led / "brightness").write_text(f"{value}\n")
        except PermissionError:
            sp.run(["sudo", "tee", str(led / "brightness")], input=f"{value}\n", text=True,
                   stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        return
