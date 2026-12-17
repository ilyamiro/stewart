"""
The greeting said at start-up, one of `start-up.answers` of the language file, in which [get_part_of_day] stands for
the part of the day and [get_weather_description] for today's weather, both from `answers` of the language file. Only
the greeting has them: what else is said is said as it is.
"""
import random
from datetime import datetime

from api.services.weather import fetch_weather


def part_of_day(hour: int) -> str:
    """The key of `answers.part_of_day` for the hour: night, morning, afternoon or evening."""
    if hour <= 3:
        return "night"
    if hour <= 12:
        return "morning"
    if hour <= 16:
        return "afternoon"
    return "evening"


def _weather(answers: dict) -> str:
    weather = fetch_weather()
    return random.choice(answers["weather_today"][weather["condition"] if weather else "unknown"])


def expand(text: str, answers: dict) -> str:
    """`text` with its [get_part_of_day] and [get_weather_description] filled in from `answers`."""
    text = text.replace("\\[", "[")
    if "[get_part_of_day]" in text:
        text = text.replace("[get_part_of_day]", answers["part_of_day"][part_of_day(datetime.now().hour)])
    if "[get_weather_description]" in text:
        text = text.replace("[get_weather_description]", _weather(answers).strip())
    return text
