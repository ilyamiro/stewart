import re
import random
from datetime import datetime
from functools import lru_cache

import snowballstemmer
from num2words import num2words

from utils.weather import fetch_weather

# unit: (one, few, many, gender of the noun for num2words)
UNITS = {
    "day": ("день", "дня", "дней", "m"),
    "hour": ("час", "часа", "часов", "m"),
    "minute": ("минута", "минуты", "минут", "f"),
    "second": ("секунда", "секунды", "секунд", "f"),
    "percent": ("процент", "процента", "процентов", "m"),
    "degree": ("градус", "градуса", "градусов", "m"),
    "cycle": ("цикл зарядки", "цикла зарядки", "циклов зарядки", "m"),
    "volt": ("вольт", "вольта", "вольт", "m"),
    "watt": ("ватт", "ватта", "ватт", "m"),
    "meters_per_second": ("метр в секунду", "метра в секунду", "метров в секунду", "m"),
}

_LATIN_KEYS = "`qwertyuiop[]asdfghjkl;'zxcvbnm,."
_LATIN_SHIFT = '~QWERTYUIOP{}ASDFGHJKL:"ZXCVBNM<>'
_RUSSIAN_KEYS = "ёйцукенгшщзхъфывапролджэячсмитьбю"
_LAYOUT = str.maketrans(_LATIN_KEYS + _LATIN_SHIFT, _RUSSIAN_KEYS + _RUSSIAN_KEYS.upper())


def other_layout(text: str) -> str:
    """`text` typed with the English keyboard layout as it would read with the Russian one: "cnjg" -> "стоп"."""
    return text.translate(_LAYOUT)


_ACCUSATIVE = {"одна": "одну", "минута": "минуту", "секунда": "секунду"}


def count(n, unit: str, accusative: bool = False) -> str:
    """
    Number in words followed by the unit in the right case, e.g. count(21, "minute") -> "двадцать одна минута".
    accusative=True gives the form after "на"/"через": "двадцать одну минуту".
    """
    one, few, many, gender = UNITS[unit]
    if isinstance(n, float) and not n.is_integer():
        return f"{num2words(n, lang='ru')} {few}"
    n = int(n)
    words = f"{num2words(n, lang='ru', gender=gender)} {_plural(abs(n), one, few, many)}".split()
    if accusative:
        words = [_ACCUSATIVE.get(w, w) for w in words]
    return " ".join(words)


def numbers_to_strings(text: str):
    def word(match):
        number = match.group(0)
        return num2words(float(number) if "." in number else int(number), lang="ru")

    return re.sub(r"[-+]?\d*\.\d+|\d+", word, text)


def find_num(text):
    if not text:
        return []
    text_lower = text.lower()

    word_to_num = {
        "ноль": 0, "нуль": 0, "нуля": 0, "нулю": 0, "нуле": 0,
        "один": 1, "одна": 1, "одно": 1, "одну": 1,
        "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5,
        "шесть": 6, "семь": 7, "восемь": 8, "девять": 9,
        "десять": 10, "одиннадцать": 11, "двенадцать": 12,
        "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "пятьнадцать": 15,
        "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18,
        "девятнадцать": 19, "двадцать": 20, "двацать": 20,
        "тридцать": 30, "трицать": 30,
        "сорок": 40, "пятьдесят": 50, "шестьдесят": 60,
        "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
        "сто": 100
    }

    numbers = []

    digit_matches = re.findall(r'\b(\d+)(?:ти|ми|ка|%|процент[а-я]*)?', text_lower)
    for m in digit_matches:
        if m.isdigit():
            numbers.append(int(m))

    if numbers:
        return numbers

    words = re.findall(r'[а-яё]+', text_lower)
    current_acc = 0
    in_acc = False
    for w in words:
        if w in word_to_num:
            val = word_to_num[w]
            if in_acc:
                if current_acc == 100 and 10 <= val < 100:
                    current_acc += val  # "сто двадцать", perhaps followed by "пять"
                elif val < 10 and current_acc >= 10:
                    current_acc += val
                    numbers.append(current_acc)
                    in_acc = False
                    current_acc = 0
                else:
                    numbers.append(current_acc)
                    current_acc = val
            else:
                current_acc = val
                in_acc = True
        else:
            if in_acc:
                numbers.append(current_acc)
                in_acc = False
                current_acc = 0
    if in_acc:
        numbers.append(current_acc)

    return numbers


def is_quantity(word: str) -> bool:
    """Whether `word` is a number or a unit, in any form: "двадцать", "минуту", "процентов"."""
    return bool(find_num(word)) or any(word == form or len(word) > 4 and word[:5] == form[:5]
                                       for *forms, _ in UNITS.values() for form in forms)


# The ending of a verb that tells what happened or what is so: "закрыл", "закрыта", "включён", "включено".
_STATEMENT = re.compile(r"(?:[аеиуыя]л[аои]?|[её]н[аоы]?|ыт[аоы]?)$")


@lru_cache(maxsize=4096)
def stem(word: str) -> str:
    """
    The lowercase `word` without its ending: "свободный" and "свободной" both give "свободн".
    Verb forms that mean something else than the order are marked, so that they differ from it: "выключись"
    and "выключен" are not "выключи".
    """
    if word.endswith("пись"):  # a noun ("запись", "подпись"), whose "сь" the stemmer would take for a reflexive one
        word = word[:-1]
    # A stemmer holds the word it works on, so threads must not share one.
    root = snowballstemmer.stemmer("russian").stemWord(word)
    if word.endswith(("ся", "сь")):
        return f"{root}+сь"
    statement = _STATEMENT.search(word)
    if statement and len(root) <= statement.start():  # otherwise it is part of the root: "смена", "сила"
        return f"{root}+"
    return root


def get_part_of_day():
    hour = datetime.now().hour
    if hour <= 3:
        return "доброй ночи"
    elif 3 < hour <= 12:
        return "доброе утро"
    elif 12 < hour <= 16:
        return "добрый день"
    elif 16 < hour <= 23:
        return "добрый вечер"


def get_weather_description():
    """
    Returns a weather description with an assistant's reaction for the day.
    """
    weather_data = fetch_weather()
    if weather_data:
        reactions = {
            "clear": [
                "Сегодня солнечно, сэр. Идеальный день, чтобы все успеть!",
                "Сэр, сегодня ясное небо. Наслаждайтесь солнечным светом!",
                "Солнце светит, сэр."
            ],
            "rain": [
                "Сегодня идет дождь, сэр. Не забудьте зонт, если пойдете на улицу.",
                "Дождливая погода сегодня, сэр. Отличный день, чтобы быть продуктивным дома!",
                "На улице мокро, сэр. Может быть, вам подойдет горячий напиток?"
            ],
            "clouds": [
                "Сегодня пасмурно, сэр.",
                "Облачно сегодня, сэр.",
                "Небо затянуто облаками, сэр."
            ],
            "snow": [
                "Сегодня снежно, сэр. Пожалуйста, оставайтесь в тепле.",
                "Идет снег, сэр.",
                "Сэр, на улице идет снег."
            ],
            "thunderstorm": [
                "Сегодня гроза, сэр. Пожалуйста, будьте осторожны, если собираетесь выйти.",
                "Приближается гроза, сэр. Подготовить список занятий в помещении?",
                "Грозовая погода сегодня, сэр. Хороший день, чтобы устроиться поуютнее дома."
            ],
            "fog": [
                "Сегодня туманно, сэр. Видимость может быть низкой.",
                "Сегодня довольно туманно, сэр.",
                "Сэр, туман сегодня густой."
            ]
        }

        return random.choice(reactions[weather_data["condition"]])
    else:
        return "Я не могу получить информацию о погоде прямо сейчас, сэр."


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
    text = re.sub(r"[^a-zA-Zа-яА-ЯёЁ.\s]", "", text)
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    text = text.strip()

    return text


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return few
    return many


def seconds_readable(total_seconds, accusative: bool = False):
    total_seconds = int(total_seconds)
    days, total_seconds = divmod(total_seconds, 86400)
    hours, total_seconds = divmod(total_seconds, 3600)
    minutes, seconds = divmod(total_seconds, 60)

    parts = [count(value, unit, accusative) for value, unit in ((days, "day"), (hours, "hour"), (minutes, "minute"))
             if value]
    if seconds or not parts:
        parts.append(count(seconds, "second", accusative))
    return " и ".join(parts)
