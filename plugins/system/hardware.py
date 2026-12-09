"""USB devices, screen brightness and keyboard backlight."""
import logging
import re
import shutil
import subprocess as sp
from pathlib import Path

from api import app

log = logging.getLogger("plugin: system")


def _set_brightness(percent: int):
    sp.run(["brightnessctl", "set", f"{max(0, min(100, percent))}%"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)


@app.action
def list_usb(**_):
    ignored = app.config.get("plugins", {}).get("system", {}).get("usb-default", [])
    lsusb = sp.run(["lsusb"], capture_output=True, text=True).stdout
    names = [re.sub(r"^.*ID [0-9a-fA-F:]+ +", "", line) for line in lsusb.strip().splitlines()]
    names = app.lang_utils.numbers_to_strings("\n".join(names).lower()).split("\n")
    devices = [n.replace(".", " ").replace(",", " ") for n in names if n and not any(i in n for i in ignored)]

    if devices:
        app.say(app.locales.translate("system", "list_usb.total_connected",
                                      count=app.lang_utils.count(len(devices), "device"),
                                      device_list=app.locales.translate("system", "list_usb.separator").join(devices)))
    else:
        app.say(app.locales.translate("system", "list_usb.no_connected"))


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
            _set_brightness(num)
        return

    match = re.search(r"\((\d+)%\)", sp.run(["brightnessctl"], capture_output=True, text=True).stdout)
    if not match:
        log.error("Could not parse brightness percentage from brightnessctl output.")
        return
    current = int(match.group(1))
    step = num if num is not None else 25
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
