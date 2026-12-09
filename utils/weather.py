"""Weather from Serpantinum's cached forecast (`serpantinum weather --json`)."""
import json
import logging
import subprocess
from datetime import date

log = logging.getLogger("weather")

# WMO weather codes (Open-Meteo, which Serpantinum uses) grouped into the conditions Stewart talks about.
_CODES = {
    "clear": (0, 1),
    "clouds": (2, 3),
    "fog": (45, 48),
    "rain": (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82),
    "snow": (71, 73, 75, 77, 85, 86),
    "thunderstorm": (95, 96, 99),
}
CONDITIONS = {code: name for name, codes in _CODES.items() for code in codes}


def _number(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _day(entry: dict) -> dict:
    return {
        "max": _number(entry.get("max")),
        "min": _number(entry.get("min")),
        "feels_like": _number(entry.get("feels_like")),
        "wind": _number(entry.get("wind")) / 3.6,  # km/h -> m/s
        "pop": _number(entry.get("pop")),
        "condition": CONDITIONS.get(entry.get("code"), "clouds"),
    }


def fetch_weather():
    """
    Returns {"temperature", "condition", "days"} where days[0] is today, or None when Serpantinum
    has no forecast. Serpantinum serves its cache and refreshes it in the background when stale.
    """
    try:
        result = subprocess.run(["serpantinum", "weather", "--json"], capture_output=True, text=True,
                                timeout=40, check=True)
        data = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        log.warning(f"serpantinum weather failed: {e}")
        return None

    if data.get("offline") or data.get("current_temp") in (None, ""):
        return None
    # The cache may come from an earlier day: skip the days that have passed since it was fetched.
    passed = (date.today() - date.fromtimestamp(_number(data.get("fetched_at"), 0))).days
    days = [_day(entry) for entry in (data.get("forecast") or [])[max(0, passed):]]
    if not days:
        return None
    return {
        "temperature": _number(data["current_temp"]),
        "condition": CONDITIONS.get(data.get("current_code"), days[0]["condition"]),
        "days": days,
    }
