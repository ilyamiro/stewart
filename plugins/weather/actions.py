"""Current weather and tomorrow's forecast, from Serpantinum."""
from api import app
from api.services.weather import fetch_weather

# Per condition: (lower bound in °C, band) checked top-down; the last band has no bound.
BANDS = {
    "clear": ((25, "hot"), (15, "warm"), (5, "cool"), (None, "cold")),
    "clouds": ((20, "warm"), (10, "cool"), (None, "cold")),
    "rain": ((20, "warm"), (10, "cool"), (None, "cold")),
    "snow": ((0, "warm"), (-5, "cool"), (None, "cold")),
    "thunderstorm": ((25, "hot"), (15, "warm"), (None, "cool")),
    "fog": ((10, "warm"), (0, "cool"), (None, "cold")),
}
# Upper bound in °C (inclusive) of each category of the `temperature` answer.
TEMPERATURE_CATEGORIES = ((0, "freezing"), (10, "cold"), (15, "cool"), (22, "mild"), (30, "warm"), (None, "hot"))
# Tomorrow's chance of precipitation (percent) from which the forecast mentions it.
PRECIPITATION_THRESHOLD = 30


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("weather", key, **kwargs)


def _degrees(value: float) -> str:
    return app.lang_utils.count(round(value), "degree")


def _wind(day: dict) -> str:
    return app.lang_utils.count(round(day["wind"]), "meters_per_second")


@app.action
def say_weather(**_):
    weather = fetch_weather()
    if not weather:
        return app.Result(_t("unavailable"))
    temperature, kind, today = weather["temperature"], weather["condition"], weather["days"][0]
    band = next(name for bound, name in BANDS[kind] if bound is None or temperature > bound)
    return app.Result(_t(f"report.{kind}.{band}", temperature=_degrees(temperature),
                         feels_like=_degrees(today["feels_like"]), wind=_wind(today)),
                      icon=f"weather-{kind}", detail=f"{temperature:.0f}°")


@app.action
def temperature(**_):
    weather = fetch_weather()
    if not weather:
        return app.Result(_t("unavailable"))
    value = weather["temperature"]
    category = next(name for bound, name in TEMPERATURE_CATEGORIES if bound is None or value <= bound)
    return app.Result(_t(f"temperature.{category}", temperature=_degrees(value)), detail=f"{value:.0f}°")


@app.action
def forecast(**_):
    weather = fetch_weather()
    if not weather or len(weather["days"]) < 2:
        return app.Result(_t("unavailable"))
    day = weather["days"][1]
    text = _t("forecast.tomorrow", condition=_t(f"forecast.condition.{day['condition']}"),
              max=_degrees(day["max"]), min=_degrees(day["min"]), wind=_wind(day))
    if day["pop"] >= PRECIPITATION_THRESHOLD:
        text += " " + _t("forecast.precipitation", percent=app.lang_utils.count(round(day["pop"]), "percent"))
    return app.Result(text, icon=f"weather-{day['condition']}", detail=f"{day['min']:.0f}° to {day['max']:.0f}°")
