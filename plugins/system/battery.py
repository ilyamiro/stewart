"""Laptop battery: quick charge level (`battery`) and a detailed health report (`battery_health`)."""
import subprocess
from pathlib import Path

from api import app

POWER_SUPPLY = Path("/sys/class/power_supply")


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("system", key, **kwargs)


def _find_battery():
    if POWER_SUPPLY.exists():
        for p in sorted(POWER_SUPPLY.iterdir()):
            if (p / "capacity").exists() and (p / "status").exists():
                return p
    return None


def _read_number(path: Path, scale: float = 1.0):
    try:
        return int(path.read_text().strip()) / scale
    except (OSError, ValueError):
        return None


def _band(value, bands):
    """First name in `bands` [(threshold, name), ..., (None, name)] whose threshold `value` reaches."""
    return next(name for threshold, name in bands if threshold is None or value >= threshold)


@app.action
def battery(**_):
    bat = _find_battery()
    if not bat:
        app.say(_t("battery.not_found"))
        return

    percentage = int(_read_number(bat / "capacity") or 0)
    app.show(detail=f"{percentage}%")
    status = (bat / "status").read_text().strip().lower()
    if status == "full":
        app.say(_t("battery.full", percent=app.lang_utils.count(percentage, "percent")))
        return
    if status == "charging":
        key = "charging." + _band(percentage, [(80, "high"), (50, "mid"), (None, "low")])
    else:
        key = "discharging." + _band(percentage, [(80, "high"), (50, "mid"), (20, "low"), (None, "critical")])
    app.say(_t(f"battery.{key}", percent=app.lang_utils.count(percentage, "percent")))


def _upower_info() -> dict:
    """`upower --show-info` of the first battery as {key: value}; empty when upower or a battery is missing."""
    try:
        devices = subprocess.check_output(["upower", "--enumerate"], text=True).split()
        device = next((d for d in devices if "battery" in d.lower()), None)
        if not device:
            return {}
        output = subprocess.check_output(["upower", "--show-info", device], text=True)
    except (OSError, subprocess.CalledProcessError):
        return {}
    return {k.strip(): v.strip() for k, v in (line.split(":", 1) for line in output.splitlines() if ":" in line)}


def _first_number(value):
    try:
        return float(str(value).split()[0].replace("%", "").replace(",", "."))
    except (ValueError, IndexError):
        return None


def _upower_seconds(value):
    """upower durations look like "5.2 hours" / "45.0 minutes" / "30 seconds"."""
    number = _first_number(value)
    if number is None:
        return None
    unit = str(value).split()[-1]
    return number * {"hours": 3600, "hour": 3600, "minutes": 60, "minute": 60}.get(unit, 1)


def get_battery_info():
    """Numeric battery readings from upower and sysfs; None when there is no battery."""
    upower = _upower_info()
    bat = _find_battery()
    if not upower and not bat:
        return None

    info = {
        "percentage": _first_number(upower.get("percentage")),
        "state": upower.get("state"),
        "energy_full": _first_number(upower.get("energy-full")),
        "energy_full_design": _first_number(upower.get("energy-full-design")),
        "energy_rate": _first_number(upower.get("energy-rate")),
        "voltage": _first_number(upower.get("voltage")),
        "temperature": _first_number(upower.get("temperature")),
        "cycle_count": _first_number(upower.get("charge-cycles")),
    }
    if bat:
        if info["percentage"] is None:
            info["percentage"] = _read_number(bat / "capacity")
        for key, filename, scale in (("cycle_count", "cycle_count", 1), ("voltage", "voltage_now", 1e6),
                                     ("energy_rate", "power_now", 1e6), ("temperature", "temp", 10)):
            value = _read_number(bat / filename, scale)
            if value is not None:
                info[key] = value
    if info["cycle_count"] is not None and info["cycle_count"] <= 0:
        info["cycle_count"] = None  # many firmwares report 0 or -1 for "unknown"

    rate, full, pct = info["energy_rate"], info["energy_full"], info["percentage"]
    info["seconds_to_empty"] = _upower_seconds(upower.get("time to empty"))
    info["seconds_to_full"] = _upower_seconds(upower.get("time to full"))
    if rate and full and pct is not None:
        if info["state"] == "discharging":
            info["seconds_to_empty"] = full * pct / 100 / rate * 3600
        elif info["state"] == "charging":
            info["seconds_to_full"] = full * (100 - pct) / 100 / rate * 3600
    return info


def generate_battery_report(info) -> str:
    """A spoken battery health report in the active language."""
    if not info:
        return _t("battery_health.unavailable")

    count = app.lang_utils.count

    def duration(seconds):
        return app.lang_utils.seconds_readable(max(60, int(seconds) // 60 * 60), accusative=True)

    report = [_t("battery_health.intro")]

    if info["percentage"] is not None:
        report.append(_t("battery_health.percentage", percent=count(round(info["percentage"]), "percent")))

    state = info["state"]
    if state in ("charging", "discharging", "fully-charged"):
        report.append(_t(f"battery_health.state.{state}"))
        if state == "discharging" and info["seconds_to_empty"]:
            report.append(_t("battery_health.time_to_empty", duration=duration(info["seconds_to_empty"])))
        elif state == "charging" and info["seconds_to_full"]:
            report.append(_t("battery_health.time_to_full", duration=duration(info["seconds_to_full"])))

    if info["energy_rate"]:
        report.append(_t("battery_health.power", power=count(round(info["energy_rate"], 1), "watt")))

    if info["energy_full"] and info["energy_full_design"]:
        health = round(info["energy_full"] / info["energy_full_design"] * 100)
        band = "good" if health > 80 else "fair" if health > 50 else "poor"
        report.append(_t(f"battery_health.health.{band}", percent=count(health, "percent")))

    if info["cycle_count"] is not None:
        cycles = int(info["cycle_count"])
        band = "low" if cycles < 100 else "mid" if cycles < 300 else "high"
        report.append(_t(f"battery_health.cycles.{band}", cycles=count(cycles, "cycle")))

    if info["temperature"] is not None:
        temperature = info["temperature"]
        band = "cool" if temperature < 30 else "normal" if temperature < 40 else "warm"
        report.append(_t(f"battery_health.temperature.{band}", temperature=count(round(temperature), "degree")))

    if info["voltage"]:
        report.append(_t("battery_health.voltage", voltage=count(round(info["voltage"], 1), "volt")))

    return " ".join(report)


@app.action
def battery_health(**_):
    app.say(generate_battery_report(get_battery_info()))
