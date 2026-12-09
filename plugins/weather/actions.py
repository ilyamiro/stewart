"""Current weather (Serpantinum cache or OpenWeather)."""
from api import app
from utils.weather import condition, fetch_weather

# Per condition: (lower bound in °C, band) checked top-down; the last band has no bound.
BANDS = {
    "clear": ((25, "hot"), (15, "warm"), (5, "cool"), (None, "cold")),
    "clouds": ((20, "warm"), (10, "cool"), (None, "cold")),
    "rain": ((20, "warm"), (10, "cool"), (None, "cold")),
    "snow": ((0, "warm"), (-5, "cool"), (None, "cold")),
    "thunderstorm": ((25, "hot"), (15, "warm"), (None, "cool")),
    "fog": ((10, "warm"), (0, "cool"), (None, "cold")),
    "haze": ((25, "hot"), (15, "warm"), (None, "cool")),
}
# Upper bound in °C (inclusive) of each category of the `temperature` answer.
TEMPERATURE_CATEGORIES = ((0, "freezing"), (10, "cold"), (15, "cool"), (22, "mild"), (30, "warm"), (None, "hot"))


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("weather", key, **kwargs)


def _degrees(value: float) -> str:
    return app.lang_utils.count(round(value), "degree")


def generate_weather_sentence():
    data = fetch_weather()
    if not data:
        return _t("unavailable")

    temperature = data["main"]["temp"]
    description = data["weather"][0]["description"]
    values = {
        "temperature": _degrees(temperature),
        "feels_like": _degrees(data["main"]["feels_like"]),
        "wind": app.lang_utils.count(round(data["wind"]["speed"]), "meters_per_second"),
        "description": description,
    }
    kind = condition(description)
    if kind not in BANDS:
        return _t("report.other", **values)
    band = next(name for bound, name in BANDS[kind] if bound is None or temperature > bound)
    return _t(f"report.{kind}.{band}", **values)


@app.action
def say_weather(**_):
    app.say(generate_weather_sentence())


@app.action
def temperature(**_):
    data = fetch_weather()
    if not data:
        app.say(_t("unavailable"))
        return
    value = data["main"]["temp"]
    category = next(name for bound, name in TEMPERATURE_CATEGORIES if bound is None or value <= bound)
    app.say(_t(f"temperature.{category}", temperature=_degrees(value)))
