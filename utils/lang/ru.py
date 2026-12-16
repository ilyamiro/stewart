import random
import re
from datetime import datetime
from functools import lru_cache

import pymorphy3
import snowballstemmer
from num2words import num2words

from utils.weather import fetch_weather

_morph = pymorphy3.MorphAnalyzer()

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
    "gigabyte": ("гигабайт", "гигабайта", "гигабайт", "m"),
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


_WORD_NUMBERS = {
    "ноль": 0, "нуль": 0,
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
    "сто": 100, "сотня": 100, "двести": 200, "триста": 300, "четыреста": 400,
    "пятьсот": 500, "шестьсот": 600, "семьсот": 700, "восемьсот": 800, "девятьсот": 900,
    "тысяча": 1000, "миллион": 1_000_000, "миллиард": 1_000_000_000,
}

_SCALE_NUMBERS = {1000, 1_000_000, 1_000_000_000}

_ORDINAL_NUMBERS = {
    "первый": 1, "второй": 2, "третий": 3, "четвертый": 4, "пятый": 5,
    "шестой": 6, "седьмой": 7, "восьмой": 8, "девятый": 9, "десятый": 10,
    "одиннадцатый": 11, "двенадцатый": 12, "тринадцатый": 13, "четырнадцатый": 14,
    "пятнадцатый": 15, "шестнадцатый": 16, "семнадцатый": 17, "восемнадцатый": 18,
    "девятнадцатый": 19, "двадцатый": 20, "тридцатый": 30, "сороковой": 40,
    "пятидесятый": 50, "шестидесятый": 60, "семидесятый": 70, "восьмидесятый": 80,
    "девяностый": 90, "сотый": 100,
}

_UNIT_NOMINATIVES = {forms[0].split()[0] for *forms, _ in UNITS.values()}
_EXTRA_QUANTITIES = {
    "полчаса", "полминуты", "полсекунды", "полтора", "полторы", "полутора",
    "половина", "половину", "половине", "половиной", "четверть", "пара", "пару",
    "максимум", "минимум", "максимальный", "минимальный", "предел",
    "утра", "вечера", "ночи", "полпервого", "полвторого", "полтретьего", "полчетвертого",
    "полпятого", "полшестого", "полседьмого", "полвосьмого", "полдевятого",
    "полдесятого", "полодиннадцатого", "полдвенадцатого",
}
_DURATION_UNITS = {"день": 86400, "час": 3600, "минута": 60, "секунда": 1}
_COMPOUND_DURATIONS = {"полчаса": 1800, "полминуты": 30, "полсекунды": 1}


@lru_cache(maxsize=4096)
def _cardinal_value(word: str):
    """Numeric value of a Russian cardinal numeral in any grammatical case, or None."""
    norm = word.replace("ё", "е")
    if norm in _WORD_NUMBERS:
        return _WORD_NUMBERS[norm]
    if not re.fullmatch(r"[а-яё]+", word):
        return None
    for parse in _morph.parse(word)[:3]:
        base = parse.normal_form.replace("ё", "е")
        if base in _WORD_NUMBERS and (
            parse.tag.POS == "NUMR"
            or base in ("один", "ноль", "нуль", "тысяча", "сотня", "миллион", "миллиард")
        ):
            return _WORD_NUMBERS[base]
    return None


@lru_cache(maxsize=4096)
def _ordinal_value(word: str):
    """Numeric value of a Russian ordinal numeral in any grammatical case ("восьмого" -> 8), or None."""
    if not re.fullmatch(r"[а-яё]+", word):
        return None
    for parse in _morph.parse(word)[:3]:
        if "Anum" in parse.tag:
            base = parse.normal_form.replace("ё", "е")
            if base in _ORDINAL_NUMBERS:
                return _ORDINAL_NUMBERS[base]
    return None


def find_ordinal(text: str):
    """First ordinal or cardinal number in `text`, combining compound ordinals ("двадцать пятого" -> 25), or None."""
    pending = None
    for word in re.findall(r"[а-яё]+|\d+", (text or "").lower()):
        if word.isdigit():
            return int(word)
        ord_val = _ordinal_value(word)
        if ord_val is not None:
            if pending is not None and pending % 10 == 0 and pending >= 20 and 1 <= ord_val <= 9:
                return pending + ord_val
            return ord_val
        card_val = _cardinal_value(word)
        if card_val is not None:
            pending = card_val if pending is None else (pending + card_val if _can_combine(pending, card_val) else card_val)
        else:
            pending = None
    nums = find_num(text)
    return nums[0] if nums else None


def _can_combine(current: int, val: int) -> bool:
    return (
        (current % 1000 == 0 and 0 < val < 1000)
        or (current % 100 == 0 and 0 < val < 100)
        or (current % 100 >= 20 and current % 10 == 0 and 0 < val < 10)
    )


def find_num(text, ordinals=False):
    """The cardinal numbers in `text`, in order, across grammatical cases and mixed digits/words."""
    if not text:
        return []
    text_lower = text.lower()
    numbers = []
    total = 0
    current = None
    last_scale = None

    def flush():
        nonlocal total, current, last_scale
        if current is not None or last_scale is not None:
            numbers.append(total + (current or 0))
            total = 0
            current = None
            last_scale = None

    for tok in re.findall(r"\d+(?:ти|ми|ка|%|процент[а-яё]*)?|[а-яё]+", text_lower):
        digits = re.match(r"^(\d+)", tok)
        if digits:
            flush()
            numbers.append(int(digits.group(1)))
            continue

        val = _cardinal_value(tok)
        if val is None:
            ordinal = _ordinal_value(tok) if ordinals else None
            if ordinal is None:
                flush()
                continue
            # An ordinal ends its number: "первого | две тысячи двадцать седьмого".
            if current is not None and not _can_combine(current, ordinal):
                flush()
            current = (current or 0) + ordinal
            flush()
            continue

        if val in _SCALE_NUMBERS:
            if last_scale is not None and val >= last_scale:
                if current is not None:
                    numbers.append(total)
                    total = current * val
                    current = None
                else:
                    flush()
                    total = val
            else:
                mult = current if current is not None else 1
                total += mult * val
                current = None
            last_scale = val
            continue

        if current is None:
            current = val
        elif _can_combine(current, val):
            current += val
        else:
            flush()
            current = val

    flush()
    return numbers


def _unit_seconds(word: str):
    """Seconds per unit for a Russian duration unit word in any case, or None."""
    if not re.fullmatch(r"[а-яё]+", word):
        return None
    for parse in _morph.parse(word)[:3]:
        if parse.normal_form in _DURATION_UNITS and parse.tag.POS in ("NOUN", "ADVB"):
            return _DURATION_UNITS[parse.normal_form]
    return None


def parse_duration(text: str) -> int:
    """Seconds described by e.g. 'на полчаса', 'через полторы минуты', 'два с половиной часа', 'на 5'."""
    if not text:
        return 0
    tokens = re.findall(r"\d+[.,]\d+|\d+|[а-яё]+", text.lower())
    items = []
    current_int = None

    def flush_int():
        nonlocal current_int
        if current_int is not None:
            items.append(("num", current_int))
            current_int = None

    for tok in tokens:
        if re.fullmatch(r"\d+[.,]\d+", tok):
            flush_int()
            items.append(("num", float(tok.replace(",", "."))))
        elif tok.isdigit():
            flush_int()
            items.append(("num", int(tok)))
        elif tok in _COMPOUND_DURATIONS:
            flush_int()
            items.append(("secs", _COMPOUND_DURATIONS[tok]))
        elif tok in ("полтора", "полторы", "полутора"):
            flush_int()
            items.append(("num", 1.5))
        elif tok == "четверть":
            flush_int()
            items.append(("num", 0.25))
        elif tok in ("половина", "половину", "половине", "половиной"):
            flush_int()
            items.append(("half", 0.5))
        elif tok in ("пара", "пару", "пары"):
            flush_int()
            items.append(("num", 2))
        else:
            val = _cardinal_value(tok)
            if val is not None:
                if current_int is None:
                    current_int = val
                elif val == 1000 and 1 <= current_int < 1000:
                    current_int *= 1000
                elif _can_combine(current_int, val):
                    current_int += val
                else:
                    items.append(("num", current_int))
                    current_int = val
            else:
                flush_int()
                unit = _unit_seconds(tok)
                if unit is not None:
                    items.append(("unit", unit))
    flush_int()

    total = 0.0
    pending = None
    last_unit = None
    saw_unit = False

    for i, (kind, value) in enumerate(items):
        if kind == "secs":
            total += value
            saw_unit = True
            last_unit = value
            pending = None
        elif kind == "num":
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


_PERCENT_WORDS = {
    "процент", "максимум", "минимум", "максимальный", "минимальный", "предел",
    "половина", "половину", "половины", "половине", "половиной", "полный", "полную",
}
_DURATION_EXTRA = {
    "день", "час", "минута", "секунда",
    "полчаса", "полминуты", "полсекунды", "полтора", "полторы", "полутора",
    "половина", "половину", "половине", "половиной", "четверть", "пара", "пару", "пары",
}
_ORDINAL_EXTRA = {"номер"}
_DATE_EXTRA = {"год", "года", "году", "число", "числа", "был", "было", "была", "будет"}


# How much the agent is to think, see plugins/antigravity/models.py: Russian words by their normal form or as they are, and the
# English ones as they are heard.
_EFFORTS = {
    "минимальный": "minimal", "минимум": "minimal", "низкий": "low", "слабый": "low", "low": "low", "лоу": "low", "лов": "low",
    "средний": "medium", "medium": "medium", "медиум": "medium", "мидиум": "medium",
    "высокий": "high", "сильный": "high", "high": "high", "хай": "high", "xhigh": "xhigh",
    "максимальный": "max", "максимум": "max", "max": "max", "макс": "max",
    "выше": "higher", "повыше": "higher", "больше": "higher", "побольше": "higher", "сильнее": "higher", "посильнее": "higher",
    "ниже": "lower", "пониже": "lower", "меньше": "lower", "поменьше": "lower", "слабее": "lower",
}
_VERY = {"экстра", "икс", "очень", "extra", "x"}


def _effort(word: str) -> str | None:
    if word in _EFFORTS or not re.fullmatch(r"[а-я]+", word):
        return _EFFORTS.get(word)
    return next((_EFFORTS[parse.normal_form] for parse in _morph.parse(word)[:3]
                 if parse.tag.POS != "COMP" and parse.normal_form in _EFFORTS), None)


def find_effort(text: str) -> str | None:
    """The thinking level named in `text`, one that plugins/antigravity/models.py knows, or None."""
    words = re.findall(r"[а-яa-z]+", (text or "").lower().replace("ё", "е"))
    found = next(filter(None, map(_effort, words)), None)
    return "xhigh" if found == "high" and _VERY & set(words) else found


@lru_cache(maxsize=4096)
def is_quantity(word: str, kind: str | None = None) -> bool:
    """Whether `word` is a quantity of `kind` ('percent'|'duration'|'ordinal'|'date'|'effort', or any when None)."""
    if not word:
        return False
    low = word.lower()
    norm = low.replace("ё", "е")
    if kind == "effort":
        return norm in _VERY or _effort(norm) is not None

    if re.fullmatch(r"\d+(?:%|процент[а-яё]*)", norm):
        return kind in (None, "percent")
    if re.fullmatch(r"\d+(?:ти|ми|ка)?", norm):
        return True
    if _cardinal_value(norm) is not None:
        return True

    if kind == "percent":
        if norm in _PERCENT_WORDS:
            return True
        if re.fullmatch(r"[а-яё]+", low):
            for parse in _morph.parse(low)[:3]:
                if parse.normal_form.replace("ё", "е") in _PERCENT_WORDS:
                    return True
        return False

    if kind == "duration":
        if norm in _DURATION_EXTRA:
            return True
        if re.fullmatch(r"[а-яё]+", low):
            for parse in _morph.parse(low)[:3]:
                if parse.normal_form.replace("ё", "е") in _DURATION_EXTRA:
                    return True
        return False

    if kind == "ordinal":
        if norm in _ORDINAL_EXTRA or _ordinal_value(low) is not None:
            return True
        return False

    if kind == "date":
        if norm in _DATE_EXTRA or _ordinal_value(low) is not None:
            return True
        if re.fullmatch(r"[а-яё]+", low):
            for parse in _morph.parse(low)[:3]:
                if parse.normal_form.replace("ё", "е") in _DATE_EXTRA:
                    return True
        return False

    if norm in _EXTRA_QUANTITIES or norm in _PERCENT_WORDS or norm in _DATE_EXTRA:
        return True
    if not re.fullmatch(r"[а-яё]+", low):
        return False
    for parse in _morph.parse(low)[:3]:
        base = parse.normal_form.replace("ё", "е")
        if base in _UNIT_NOMINATIVES or base in _EXTRA_QUANTITIES or base in _PERCENT_WORDS:
            return True
        if "Anum" in parse.tag and base in _ORDINAL_NUMBERS:
            return True
    return False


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
