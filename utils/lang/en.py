import random
import re
from datetime import datetime

from num2words import num2words

from utils.weather import fetch_weather

UNITS = {
    "day": "day", "hour": "hour", "minute": "minute", "second": "second", "percent": None,
    "degree": "degree", "cycle": "charge cycle", "volt": "volt", "watt": "watt",
    "meters_per_second": None, "gigabyte": "gigabyte",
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

_ORDINAL_NUMBERS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
    "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
    "nineteenth": 19, "twentieth": 20, "thirtieth": 30, "fortieth": 40,
    "fiftieth": 50, "sixtieth": 60, "seventieth": 70, "eightieth": 80,
    "ninetieth": 90, "hundredth": 100,
}

_SCALE_WORDS = {"thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}

_DURATION_UNITS = {
    "day": 86400, "days": 86400,
    "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600,
    "minute": 60, "minutes": 60, "min": 60, "mins": 60,
    "second": 1, "seconds": 1, "sec": 1, "secs": 1,
}

_EXTRA_QUANTITIES = {
    "half", "quarter", "couple", "max", "maximum", "min", "minimum",
    "percentage", "hr", "hrs", "mins", "sec", "secs", "past", "o'clock", "oclock", "am", "pm",
}


def find_ordinal(text: str):
    """First ordinal or cardinal number in `text`, combining compound ordinals ("twenty fifth" -> 25), or None."""
    pending = None
    for word in re.findall(r"\d+(?:st|nd|rd|th)?|[a-z]+", (text or "").lower()):
        m = re.fullmatch(r"(\d+)(?:st|nd|rd|th)?", word)
        if m:
            return int(m.group(1))
        if word in _ORDINAL_NUMBERS:
            ord_val = _ORDINAL_NUMBERS[word]
            if pending is not None and pending % 10 == 0 and pending >= 20 and 1 <= ord_val <= 9:
                return pending + ord_val
            return ord_val
        if word in _WORD_NUMBERS:
            pending = _WORD_NUMBERS[word]
        else:
            pending = None
    nums = find_num(text)
    return nums[0] if nums else None


def find_num(text, ordinals=False):
    """
    The numbers in `text`, in order: "one hour twenty five minutes" -> [1, 25]; with `ordinals` also those that end in
    one: "december twenty fifth" -> [25].
    """
    numbers = []
    total = 0
    current = None  # the number being read, e.g. 20 after "twenty"
    last_scale = None
    words = re.findall(r"[a-z]+|\d+", (text or "").lower())

    def flush():
        nonlocal total, current, last_scale
        if current is not None or last_scale is not None:
            numbers.append(total + (current or 0))
            total = 0
            current = None
            last_scale = None

    for i, word in enumerate(words):
        if word in _SCALE_WORDS:
            scale = _SCALE_WORDS[word]
            if last_scale is not None and scale >= last_scale:
                if current is not None:
                    numbers.append(total)
                    total = current * scale
                    current = None
                else:
                    flush()
                    total = scale
            else:
                mult = current if current is not None else 1
                total += mult * scale
                current = None
            last_scale = scale
            continue
        value = _WORD_NUMBERS.get(word)
        if word == "hundred":
            if current is not None and 1 <= current <= 9:
                current *= 100
                continue
            value = 100
        elif word == "and" and current and current % 100 == 0 and words[i + 1:i + 2] and words[i + 1] in _WORD_NUMBERS:
            continue  # "one hundred and twenty"
        if value is None and ordinals and word in _ORDINAL_NUMBERS:
            ordinal = _ORDINAL_NUMBERS[word]
            if current is not None and not (current % 10 == 0 and current >= 20 and ordinal < 10):
                flush()
            current = (current or 0) + ordinal
            flush()
        elif value is None:
            flush()
            if word.isdigit():
                numbers.append(int(word))
        elif current and 0 < value and (
                (current % 100 == 0 and value < 100)
                or (current % 100 >= 20 and current % 10 == 0 and value < 10)):
            current += value
        else:
            if current is not None:
                flush()
            current = value
    flush()
    return numbers


def parse_duration(text: str) -> int:
    """Seconds described by e.g. 'half an hour', 'one and a half minutes', '1 hour 20 minutes', '5'."""
    if not text:
        return 0
    tokens = re.findall(r"\d+\.\d+|\d+|[a-z]+", text.lower())
    items = []
    current_int = None

    def flush_int():
        nonlocal current_int
        if current_int is not None:
            items.append(("num", current_int))
            current_int = None

    for i, tok in enumerate(tokens):
        if re.fullmatch(r"\d+\.\d+", tok):
            flush_int()
            items.append(("num", float(tok)))
        elif tok.isdigit():
            flush_int()
            items.append(("num", int(tok)))
        elif tok == "half":
            flush_int()
            items.append(("half", 0.5))
        elif tok == "quarter":
            flush_int()
            items.append(("num", 0.25))
        elif tok == "couple":
            flush_int()
            items.append(("num", 2))
        elif tok == "and" and current_int and current_int % 100 == 0 and tokens[i + 1:i + 2] and tokens[i + 1] in _WORD_NUMBERS:
            continue
        elif tok in _WORD_NUMBERS or tok in ("hundred", "thousand"):
            val = _WORD_NUMBERS.get(tok)
            if tok == "hundred":
                if current_int is not None and 1 <= current_int <= 9:
                    current_int *= 100
                    continue
                val = 100
            elif tok == "thousand":
                if current_int is not None and 1 <= current_int < 1000:
                    current_int *= 1000
                    continue
                val = 1000
            if current_int and 0 < val and (
                    (current_int % 1000 == 0 and val < 1000)
                    or (current_int % 100 == 0 and val < 100)
                    or (current_int % 100 >= 20 and current_int % 10 == 0 and val < 10)):
                current_int += val
            else:
                flush_int()
                current_int = val
        else:
            flush_int()
            if tok in _DURATION_UNITS:
                items.append(("unit", _DURATION_UNITS[tok]))
    flush_int()

    total = 0.0
    pending = None
    last_unit = None
    saw_unit = False

    for i, (kind, value) in enumerate(items):
        if kind == "num":
            if pending is not None and last_unit == 3600:
                total += pending * 60
                last_unit = 60
            pending = value
        elif kind == "half":
            next_is_unit = i + 1 < len(items) and items[i + 1][0] == "unit"
            if pending is not None:
                pending += 0.5
            elif next_is_unit:
                pending = 0.5
            elif last_unit is not None:
                total += 0.5 * last_unit
        elif kind == "unit":
            saw_unit = True
            qty = 1 if pending is None else pending
            total += qty * value
            pending = None
            last_unit = value

    if pending is not None and (not saw_unit or last_unit == 3600):
        total += pending * 60
    return round(total)


_PERCENT_WORDS = {"percent", "percentage", "max", "maximum", "min", "minimum", "half", "full"}
_DURATION_WORDS = set(_DURATION_UNITS) | {"half", "quarter", "couple"}
_ORDINAL_EXTRA = {"number"}
_DATE_EXTRA = {"year", "was", "will", "be"}


# How much the agent is to think, see plugins/antigravity/models.py
_EFFORTS = {
    "minimal": "minimal", "minimum": "minimal", "low": "low", "medium": "medium", "middle": "medium", "average": "medium",
    "high": "high", "xhigh": "xhigh", "max": "max", "maximum": "max", "maximal": "max",
    "higher": "higher", "more": "higher", "harder": "higher", "up": "higher",
    "lower": "lower", "less": "lower", "down": "lower",
}
_VERY = {"extra", "very", "x"}


def find_effort(text: str) -> str | None:
    """The thinking level named in `text`, one that plugins/antigravity/models.py knows, or None."""
    words = re.findall(r"[a-z]+", (text or "").lower())
    found = next((_EFFORTS[word] for word in words if word in _EFFORTS), None)
    return "xhigh" if found == "high" and _VERY & set(words) else found


def is_quantity(word: str, kind: str | None = None) -> bool:
    """Whether `word` is a quantity of `kind` ('percent'|'duration'|'ordinal'|'date'|'effort', or any when None)."""
    w = (word or "").lower()
    if not w:
        return False
    if kind == "effort":
        return w in _EFFORTS or w in _VERY

    if re.fullmatch(r"\d+%", w):
        return kind in (None, "percent")
    if w.isdigit() or w in _WORD_NUMBERS or w in ("hundred", "thousand", "million", "billion"):
        return True

    is_ord = w in _ORDINAL_NUMBERS or bool(re.fullmatch(r"\d+(?:st|nd|rd|th)", w))
    if kind == "percent":
        return w in _PERCENT_WORDS
    if kind == "duration":
        return w in _DURATION_WORDS
    if kind == "ordinal":
        return w in _ORDINAL_EXTRA or is_ord
    if kind == "date":
        return w in _DATE_EXTRA or is_ord

    return (w in _EXTRA_QUANTITIES or w in _DURATION_WORDS or w in _PERCENT_WORDS or w in _DATE_EXTRA
            or is_ord or w.removesuffix("s") in UNITS)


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