"""Screen brightness and keyboard backlight."""
import logging
import shutil
import subprocess as sp
from pathlib import Path

from api import app

log = logging.getLogger("plugin: system")


def _set_brightness(percent: int):
    # Serpantinum drives the laptop backlight, or external monitors over DDC.
    app.desktop.run_serp("brightness", "set", str(max(0, min(100, percent))))


@app.action
def brightness(command, context="", **_):
    """Parameter `command`: set / up / down. Context may hold a number, "max" or "min"."""
    mode = command.parameters.get("command", "set")
    text = str(context or command.parameters.get("context") or "").strip().lower()

    if any(w in text for w in ("max", "максимум", "максимальная", "предел")):
        mode, num = "set", 100
    elif any(w in text for w in ("min", "минимум", "минимальная", "ноль", "нуля", "нулю")):
        mode, num = "set", 0
    else:
        numbers = app.lang_utils.find_num(text)
        num = numbers[0] if numbers else None

    if mode == "set":
        if num is None:
            log.warning("Brightness 'set' without a target value; keeping current brightness.")
        else:
            app.show(detail=f"{num}%")
            _set_brightness(num)
        return

    current = app.desktop.serp_output("brightness", "get")
    if not current.isdigit():  # -1 when there is nothing to read
        log.error(f"Could not read the brightness from Serpantinum: {current!r}")
        return
    current = int(current)
    step = num if num is not None else 25
    app.show(detail=f"+{step}%" if mode == "up" else f"−{step}%")
    _set_brightness(current + step if mode == "up" else current - step)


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
