"""Current weather and tomorrow's forecast, from Serpantinum."""
from api import app
from utils.weather import fetch_weather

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


def _show(condition: str, text: str):
    app.show(icon=f"weather-{condition}", detail=text)


def _wind(day: dict) -> str:
    return app.lang_utils.count(round(day["wind"]), "meters_per_second")


def generate_weather_sentence():
    data = fetch_weather()
    if not data:
        return _t("unavailable")

    temperature, kind, today = data["temperature"], data["condition"], data["days"][0]
    _show(kind, f"{temperature:.0f}°")
    band = next(name for bound, name in BANDS[kind] if bound is None or temperature > bound)
    return _t(f"report.{kind}.{band}", temperature=_degrees(temperature),
              feels_like=_degrees(today["feels_like"]), wind=_wind(today))


@app.action
def say_weather(**_):
    app.say(generate_weather_sentence())


@app.action
def temperature(**_):
    data = fetch_weather()
    if not data:
        app.say(_t("unavailable"))
        return
    value = data["temperature"]
    app.show(detail=f"{value:.0f}°")
    category = next(name for bound, name in TEMPERATURE_CATEGORIES if bound is None or value <= bound)
    app.say(_t(f"temperature.{category}", temperature=_degrees(value)))


@app.action
def forecast(**_):
    data = fetch_weather()
    if not data or len(data["days"]) < 2:
        app.say(_t("unavailable"))
        return
    day = data["days"][1]
    _show(day["condition"], f"{day['min']:.0f}° to {day['max']:.0f}°")
    text = _t("forecast.tomorrow", condition=_t(f"forecast.condition.{day['condition']}"),
              max=_degrees(day["max"]), min=_degrees(day["min"]), wind=_wind(day))
    if day["pop"] >= PRECIPITATION_THRESHOLD:
        text += " " + _t("forecast.precipitation", percent=app.lang_utils.count(round(day["pop"]), "percent"))
    app.say(text)
