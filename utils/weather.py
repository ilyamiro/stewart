import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from utils.constants import MY_CITY_LAT, MY_CITY_LON, OPENWEATHER_API, OPENWEATHER_API_KEY


# Checked in order: "thunderstorm with light rain" is a thunderstorm.
CONDITIONS = (
    ("thunderstorm", ("thunder", "storm", "гроз")),
    ("snow", ("snow", "sleet", "снег")),
    ("rain", ("rain", "drizzle", "shower", "дожд", "ливен", "морос")),
    ("fog", ("fog", "mist", "туман")),
    ("haze", ("haze", "smoke", "dust", "sand", "дымк", "мгл")),
    ("clouds", ("cloud", "overcast", "облач", "пасмур")),
    ("clear", ("clear", "sun", "ясн", "солн")),
)


def condition(description: str):
    """Maps a free-text weather description (English or Russian) to one of the CONDITIONS keys, or None."""
    lowered = (description or "").lower()
    return next((name for name, words in CONDITIONS if any(w in lowered for w in words)), None)


def fetch_weather():
    serpantinum_cache = Path.home() / ".cache/serpantinum/weather/weather.json"
    data = None
    if serpantinum_cache.exists():
        try:
            mtime = os.path.getmtime(serpantinum_cache)
            if time.time() - mtime < 7200:
                with open(serpantinum_cache, "r", encoding="utf-8") as f:
                    data = json.load(f)
        except Exception:
            data = None

    if not data and shutil.which("serpantinum"):
        try:
            res = subprocess.run(
                ["serpantinum", "weather", "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=5
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout)
        except Exception:
            data = None

    if data and "current_temp" in data:
        try:
            temp = float(data.get("current_temp", 0.0))
            forecast0 = (data.get("forecast") or [{}])[0]
            feels_like = float(forecast0.get("feels_like", temp))
            wind = float(forecast0.get("wind", 0.0))
            humidity = float(forecast0.get("humidity", 50.0))
            temp_min = float(forecast0.get("min", temp))
            temp_max = float(forecast0.get("max", temp))
            raw_desc = str(forecast0.get("desc", "Clear")).strip()

            weather_desc = condition(raw_desc) or raw_desc.lower()

            return {
                "main": {
                    "temp": temp,
                    "feels_like": feels_like,
                    "temp_min": temp_min,
                    "temp_max": temp_max,
                    "humidity": humidity,
                },
                "weather": [
                    {
                        "description": weather_desc,
                        "main": raw_desc,
                    }
                ],
                "wind": {
                    "speed": wind,
                }
            }
        except Exception:
            pass

    import requests
    params = {
        "lat": MY_CITY_LAT,
        "lon": MY_CITY_LON,
        "appid": OPENWEATHER_API_KEY,
        "units": "metric",
        "lang": "en"
    }

    try:
        response = requests.get(OPENWEATHER_API, params=params, timeout=5)
        response.raise_for_status()
        return response.json()
    except Exception:
        return None
