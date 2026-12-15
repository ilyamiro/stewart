import re
import random
from datetime import datetime

from num2words import num2words

from utils.weather import fetch_weather

UNITS = {
    "day": "day", "hour": "hour", "minute": "minute", "second": "second", "percent": None,
    "degree": "degree", "cycle": "charge cycle", "volt": "volt", "watt": "watt",
    "meters_per_second": None,
}
_IRREGULAR = {"percent": ("percent", "percent"), "meters_per_second": ("meter per second", "meters per second")}


_RUSSIAN_KEYS = "ёйцукенгшщзхъфывапролджэячсмитьбю"
_LATIN_KEYS = "`qwertyuiop[]asdfghjkl;'zxcvbnm,."
_LATIN_SHIFT = '~QWERTYUIOP{}ASDFGHJKL:"ZXCVBNM<>'
_LAYOUT = str.maketrans(_RUSSIAN_KEYS + _RUSSIAN_KEYS.upper(), _LATIN_KEYS + _LATIN_SHIFT)


def other_layout(text: str) -> str:
    """`text` typed with the Russian keyboard layout as it would read with the English one: "ыещз" -> "stop"."""
    return text.translate(_LAYOUT)


def count(n, unit: str, accusative: bool = False) -> str:
    """Number in words followed by the unit in the right form, e.g. count(2, "hour") -> "two hours".
    `accusative` exists for parity with languages that inflect; English ignores it."""
    one, many = _IRREGULAR.get(unit) or (UNITS[unit], UNITS[unit] + "s")
    return f"{num2words(n)} {one if abs(n) == 1 else many}"


_WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def find_num(text):
    """The numbers in `text`, in order: "one hour twenty five minutes" -> [1, 25]."""
    numbers = []
    current = None  # the number being read, e.g. 20 after "twenty"
    words = re.findall(r"[a-z]+|\d+", (text or "").lower())
    for i, word in enumerate(words):
        value = _WORD_NUMBERS.get(word)
        if word == "hundred":
            if current is not None and 1 <= current <= 9:
                current *= 100
                continue
            value = 100
        elif word == "and" and current and current % 100 == 0 and words[i + 1:i + 2] and words[i + 1] in _WORD_NUMBERS:
            continue  # "one hundred and twenty"
        if value is None:
            if current is not None:
                numbers.append(current)
                current = None
            if word.isdigit():
                numbers.append(int(word))
        elif current and 0 < value and (
                (current % 100 == 0 and value < 100) or (current % 100 >= 20 and current % 10 == 0 and value < 10)):
            current += value
        else:
            if current is not None:
                numbers.append(current)
            current = value
    if current is not None:
        numbers.append(current)
    return numbers


def is_quantity(word: str) -> bool:
    """Whether `word` is a number or a unit: "twenty", "minutes", "percent"."""
    return bool(find_num(word)) or word.removesuffix("s") in UNITS


def format_time_passed(seconds):
    if seconds < 60:
        return f"{int(seconds)} seconds"
    elif seconds < 3600:
        return f"{int(seconds // 60)} minutes"
    else:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours} hours and {minutes} minutes"


def stem(word: str) -> str:
    """The word itself: English commands have no endings to look past."""
    return word


def get_part_of_day():
    hour = datetime.now().hour
    if hour <= 3:
        return "night"
    elif 3 < hour <= 12:
        return "morning"
    elif 12 < hour <= 16:
        return "afternoon"
    elif 16 < hour <= 23:
        return "evening"


def get_weather_description():
    """
    Returns a weather description with an assistant's reaction for the day.

    Example: "It's sunny today, sir. A perfect day to get things done!"
    """
    weather_data = fetch_weather()
    if weather_data:
        reactions = {
            "clear": [
                "It's sunny today, sir. A perfect day to get things done!",
                "Sir, it’s clear skies today. Enjoy the sunshine!",
                "The sun is out, sir"
            ],
            "rain": [
                "It's raining today, sir. Don't forget your umbrella if you're heading out. ",
                "Rainy weather today, sir. A good day to stay productive indoors!",
                "It’s wet outside, sir. Perhaps a warm drink would suit you?"
            ],
            "clouds": [
                "It's cloudy today, sir",
                "Cloudy weather today, sir",
                "It’s overcast today, sir"
            ],
            "snow": [
                "Snowy conditions today, sir. Please stay warm.",
                "It’s snowing today, sir.",
                "Sir, the snow is falling outside"
            ],
            "thunderstorm": [
                "It’s stormy today, sir. Please stay safe if you're heading out.",
                "Thunderstorms are rolling in, sir. Shall I prepare an indoor activity list?",
                "Stormy weather today, sir. A good day to stay cozy indoors."
            ],
            "fog": [
                "Foggy weather today, sir. Visibility might be low outside.",
                "It’s quite foggy today, sir",
                "Sir, the fog is dense today. "
            ]
        }

        return random.choice(reactions[weather_data["condition"]])
    else:
        return "I'm unable to fetch the weather information right now, sir."


def seconds_readable(total_seconds, accusative: bool = False):
    total_seconds = int(total_seconds)
    days, total_seconds = divmod(total_seconds, 86400)
    hours, total_seconds = divmod(total_seconds, 3600)
    minutes, seconds = divmod(total_seconds, 60)

    parts = [count(value, unit) for value, unit in ((days, "day"), (hours, "hour"), (minutes, "minute")) if value]
    if seconds or not parts:
        parts.append(count(seconds, "second"))
    return " and ".join(parts)


def numbers_to_strings(text: str):
    def word(match):
        number = match.group(0)
        return num2words(float(number) if "." in number else int(number), lang="en")

    return re.sub(r"[-+]?\d*\.\d+|\d+", word, text)


def normalize(text: str) -> str:
    """
    Normalize the input text by converting numbers to words, removing unwanted characters,
    reducing spaces, and converting to lowercase.

    Parameters:
    - text (str): The input text to normalize.

    Returns:
    str: Normalized text.
    """
    text = numbers_to_strings(text)
    text = re.sub(r"[^a-zA-Z.\s]", "", text)
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    text = text.strip()

    return text