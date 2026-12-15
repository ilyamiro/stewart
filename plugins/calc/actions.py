"""Offline arithmetic calculator and currency-free unit converter."""
import ast
import math
import operator
import re

from num2words import num2words

from api import app
from utils.lang import en, ru

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_MAX_EXPONENT = 1000


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("calc", key, **kwargs)


def _is_real_finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _safe_eval(node):
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        val = float(node.value)
        return val if math.isfinite(val) else None
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        operand = _safe_eval(node.operand)
        if operand is None:
            return None
        res = _UNARY_OPS[type(node.op)](operand)
        return res if _is_real_finite(res) else None
    if isinstance(node, ast.BinOp):
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Pow):
            if abs(right) > _MAX_EXPONENT:
                raise ValueError("exponent too large")
            try:
                res = left ** right
            except OverflowError:
                return None
            return res if _is_real_finite(res) else None
        if type(node.op) in _BIN_OPS:
            try:
                res = _BIN_OPS[type(node.op)](left, right)
            except OverflowError:
                return None
            return res if _is_real_finite(res) else None
    raise ValueError("unsupported expression")


def _replace_word_numbers(text: str, lang: str) -> str:
    """Replaces contiguous spoken cardinal number sequences with digits while preserving operators."""
    helpers = ru if lang == "ru" else en
    tokens = re.findall(r"\d+(?:[.,]\d+)?e[+-]?\d+|\d+[.,]\d+|\d+|[а-яёa-z]+|\*\*|[+\-*/^()%]", text.lower())
    out = []
    num_buf = []

    def is_num_word(tok: str) -> bool:
        if lang == "ru":
            return bool(re.fullmatch(r"[а-яё]+", tok)) and ru._cardinal_value(tok) is not None
        return tok in en._WORD_NUMBERS or tok in ("hundred", "thousand", "million", "billion")

    def flush():
        if num_buf:
            vals = helpers.find_num(" ".join(num_buf))
            out.extend(str(v) for v in vals)
            num_buf.clear()

    for i, tok in enumerate(tokens):
        if is_num_word(tok) or (lang == "en" and tok == "and" and num_buf and i + 1 < len(tokens) and is_num_word(tokens[i + 1])):
            num_buf.append(tok)
        else:
            flush()
            out.append(tok)
    flush()
    return " ".join(out)


_RU_DENOMS = {
    "десятая": 10, "десятых": 10,
    "сотая": 100, "сотых": 100,
    "тысячная": 1000, "тысячных": 1000,
    "десятитысячная": 10000, "десятитысячных": 10000,
}


def _replace_ordinal_powers(s: str, lang: str) -> str:
    """Rewrites 'в десятой степени' / 'to the tenth power' before cardinal replacement."""
    if lang == "ru":
        def ru_pow(m):
            sign = "-" if m.group(1) else ""
            raw = m.group(2).strip()
            parts = raw.split()
            if not all(re.fullmatch(r"\d+(?:-?[а-яё]+)?", p) or ru._ordinal_value(p) is not None or ru._cardinal_value(p) is not None for p in parts):
                return m.group(0)
            exp = ru.find_ordinal(raw)
            if exp is None:
                return m.group(0)
            return f" ** ({sign}{exp}) " if sign else f" ** {exp} "
        return re.sub(
            r"\bв\s+(минус\s+)?((?:[а-яё]+|\d+(?:-?[а-яё]+)?)(?:\s+(?:[а-яё]+|\d+(?:-?[а-яё]+)?)){0,2})\s+степени\b",
            ru_pow, s,
        )

    def en_pow(m):
        sign = "-" if m.group(1) else ""
        raw = m.group(2).strip()
        parts = raw.split()
        if not all(re.fullmatch(r"\d+(?:st|nd|rd|th)?", p) or p in en._ORDINAL_NUMBERS or p in en._WORD_NUMBERS for p in parts):
            return m.group(0)
        exp = en.find_ordinal(raw)
        if exp is None:
            return m.group(0)
        return f" ** ({sign}{exp}) " if sign else f" ** {exp} "
    return re.sub(
        r"\bto\s+the\s+(minus\s+|negative\s+)?((?:[a-z]+|\d+(?:st|nd|rd|th)?)(?:\s+[a-z]+)?)\s+power\b",
        en_pow, s,
    )


def _normalize_numbers(text: str, lang: str) -> str:
    """Normalizes spoken numerals, fractions, and decimals into numeric literals."""
    s = text.lower().replace("ё", "е").replace("×", "*").replace("÷", "/").replace("−", "-")
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    s = _replace_ordinal_powers(s, lang)
    s = _replace_word_numbers(s, lang)

    # Compound Russian fractions/scales and mixed fractions in both languages.
    s = re.sub(r"\bполмиллиона\b", "500000", s)
    s = re.sub(r"\bполтысячи\b", "500", s)
    s = re.sub(r"\bполтор[аы]\b", "1.5", s)
    s = re.sub(r"\b(\d+)\s+с\s+половиной\b", lambda m: str(int(m.group(1)) + 0.5), s)
    s = re.sub(r"\b(\d+)\s+с\s+четвертью\b", lambda m: str(int(m.group(1)) + 0.25), s)
    s = re.sub(r"\b(\d+)\s+and\s+(?:a\s+)?half\b", lambda m: str(int(m.group(1)) + 0.5), s)
    s = re.sub(r"\b(\d+)\s+and\s+(?:a\s+)?quarter\b", lambda m: str(int(m.group(1)) + 0.25), s)

    # Spoken Russian decimals with denominators: "0 целых 5 десятых" -> 0.5, "0 целых 5 сотых" -> 0.05.
    def ru_decimal(m):
        whole, frac, denom_word = int(m.group(1)), int(m.group(2)), m.group(3)
        denom = _RU_DENOMS.get(denom_word)
        if not denom:
            return m.group(0)
        return str(whole + frac / denom)

    s = re.sub(
        r"\b(\d+)\s+цел(?:ая|ых)\s+(\d+)\s+(десят(?:ая|ых)|сот(?:ая|ых)|тысячн(?:ая|ых)|десятитысячн(?:ая|ых))\b",
        ru_decimal, s,
    )
    # Spoken decimals without denominator: "3 точка 5" / "3 point 5" / "3 целых 5" / "0 point 0 5"
    s = re.sub(
        r"\b(\d+)\s+(?:точка|запятая|целых|целая|point)\s+(\d+(?:\s+\d+)*)",
        lambda m: f"{m.group(1)}.{''.join(m.group(2).split())}",
        s,
    )
    return s


def evaluate_expression(text: str, lang: str | None = None, *, require_op: bool = False) -> float | None:
    """Safely evaluates spoken or typed arithmetic ("25 умножить на 4", "15% of 240", "sqrt 144")."""
    if not text or not text.strip():
        return None
    lang = lang or app.lang
    s = _normalize_numbers(text, lang)

    # Square root: "квадратный корень из 144" / "корень из 144" / "square root of 144" / "sqrt 144"
    sqrt_match = re.fullmatch(
        r"\s*(?:квадратный\s+корень|корень|square\s+root|sqrt)\s+(?:из|of)?\s*(?:(минус|minus|-)\s*)?(\d+(?:\.\d+)?)\s*", s
    )
    if sqrt_match:
        val = float(sqrt_match.group(2))
        if sqrt_match.group(1):
            return None
        return math.sqrt(val)

    # Percentage: "15 процентов от 240" / "15% от 240" / "15 percent of 240" / "15% of 240"
    pct_match = re.fullmatch(
        r"\s*(-?\d+(?:\.\d+)?)\s*(?:%|процент[а-я]*|percent)\s+(?:от|of)\s+(-?\d+(?:\.\d+)?)\s*", s
    )
    if pct_match:
        res = float(pct_match.group(1)) / 100.0 * float(pct_match.group(2))
        return res if _is_real_finite(res) else None

    # Multi-word operators before single-word ones.
    replacements = (
        (r"\bумножить\s+на\b", "*"),
        (r"\bумноженное\s+на\b", "*"),
        (r"\bразделить\s+на\b", "/"),
        (r"\bподелить\s+на\b", "/"),
        (r"\bделить\s+на\b", "/"),
        (r"\bв\s+степени\b", "**"),
        (r"\bв\s+степень\b", "**"),
        (r"\bв\s+квадрате\b", "** 2"),
        (r"\bв\s+кубе\b", "** 3"),
        (r"\bmultiplied\s+by\b", "*"),
        (r"\bmultiply\s+by\b", "*"),
        (r"\bdivided\s+by\b", "/"),
        (r"\bdivide\s+by\b", "/"),
        (r"\bto\s+the\s+power\s+of\b", "**"),
        (r"\braised\s+to\b", "**"),
        (r"\bsquared\b", "** 2"),
        (r"\bcubed\b", "** 3"),
        (r"\bплюс\b|\bприбавить\b|\bplus\b|\badd\b", "+"),
        (r"\bминус\b|\bвычесть\b|\bотнять\b|\bminus\b|\bsubtract\b", "-"),
        (r"\bумножить\b|\btimes\b|\bx\b", "*"),
        (r"\bразделить\b|\bделить\b|\bover\b", "/"),
        (r"\bpower\b|\^", "**"),
        (r"(?<=\d)\s+на\s+(?=\d)", " * "),
    )
    for pattern, repl in replacements:
        s = re.sub(pattern, f" {repl} ", s)

    s = re.sub(r"\s+", " ", s).strip()
    if not re.fullmatch(r"(?:\d+(?:\.\d+)?e[+-]?\d+|[\d.\s+\-*/()])+", s):
        return None
    if not re.search(r"\d", s):
        return None

    tree = ast.parse(s, mode="eval")
    if require_op and not isinstance(tree.body, ast.BinOp):
        return None
    return _safe_eval(tree)


def _format_number(value: float, lang: str) -> tuple[str, str]:
    """Returns (display_str, spoken_str) for `value`."""
    if not _is_real_finite(value):
        raise ValueError("not a finite real number")
    if abs(value - round(value)) < 1e-9:
        n = round(value)
        return str(n), num2words(n, lang=lang)
    rounded = round(value, 2)
    display = f"{rounded:.2f}".rstrip("0").rstrip(".")
    return display, num2words(float(display), lang=lang)


# Unit table: canonical_id -> (category, factor_to_base, en_singular, en_plural, ru_one, ru_few, ru_many)
_UNIT_DEFS = {
    # Length (base: meter)
    "mm": ("length", 0.001, "millimeter", "millimeters", "миллиметр", "миллиметра", "миллиметров"),
    "cm": ("length", 0.01, "centimeter", "centimeters", "сантиметр", "сантиметра", "сантиметров"),
    "m": ("length", 1.0, "meter", "meters", "метр", "метра", "метров"),
    "km": ("length", 1000.0, "kilometer", "kilometers", "километр", "километра", "километров"),
    "in": ("length", 0.0254, "inch", "inches", "дюйм", "дюйма", "дюймов"),
    "ft": ("length", 0.3048, "foot", "feet", "фут", "фута", "футов"),
    "yd": ("length", 0.9144, "yard", "yards", "ярд", "ярда", "ярдов"),
    "mi": ("length", 1609.344, "mile", "miles", "миля", "мили", "миль"),
    # Mass (base: gram)
    "mg": ("mass", 0.001, "milligram", "milligrams", "миллиграмм", "миллиграмма", "миллиграммов"),
    "g": ("mass", 1.0, "gram", "grams", "грамм", "грамма", "граммов"),
    "kg": ("mass", 1000.0, "kilogram", "kilograms", "килограмм", "килограмма", "килограммов"),
    "t": ("mass", 1_000_000.0, "ton", "tons", "тонна", "тонны", "тонн"),
    "oz": ("mass", 28.349523125, "ounce", "ounces", "унция", "унции", "унций"),
    "lb": ("mass", 453.59237, "pound", "pounds", "фунт", "фунта", "фунтов"),
    # Volume (base: liter)
    "ml": ("volume", 0.001, "milliliter", "milliliters", "миллилитр", "миллилитра", "миллилитров"),
    "l": ("volume", 1.0, "liter", "liters", "литр", "литра", "литров"),
    "cup": ("volume", 0.2365882365, "cup", "cups", "стакан", "стакана", "стаканов"),
    "pt": ("volume", 0.473176473, "pint", "pints", "пинта", "пинты", "пинт"),
    "gal": ("volume", 3.785411784, "gallon", "gallons", "галлон", "галлона", "галлонов"),
    # Speed (base: m/s)
    "mps": ("speed", 1.0, "meter per second", "meters per second", "метр в секунду", "метра в секунду", "метров в секунду"),
    "kmh": ("speed", 1000.0 / 3600.0, "kilometer per hour", "kilometers per hour", "километр в час", "километра в час", "километров в час"),
    "mph": ("speed", 1609.344 / 3600.0, "mile per hour", "miles per hour", "миля в час", "мили в час", "миль в час"),
    # Data (base: byte, binary 1024)
    "b": ("data", 1.0, "byte", "bytes", "байт", "байта", "байт"),
    "kb": ("data", 1024.0, "kilobyte", "kilobytes", "килобайт", "килобайта", "килобайт"),
    "mb": ("data", 1024.0 ** 2, "megabyte", "megabytes", "мегабайт", "мегабайта", "мегабайт"),
    "gb": ("data", 1024.0 ** 3, "gigabyte", "gigabytes", "гигабайт", "гигабайта", "гигабайт"),
    "tb": ("data", 1024.0 ** 4, "terabyte", "terabytes", "терабайт", "терабайта", "терабайт"),
    # Temperature (special affine conversion)
    "c": ("temp", None, "degree Celsius", "degrees Celsius", "градус Цельсия", "градуса Цельсия", "градусов Цельсия"),
    "f": ("temp", None, "degree Fahrenheit", "degrees Fahrenheit", "градус Фаренгейта", "градуса Фаренгейта", "градусов Фаренгейта"),
    "k": ("temp", None, "kelvin", "kelvin", "кельвин", "кельвина", "кельвинов"),
}

# Longest/multi-word aliases matched first.
_UNIT_ALIASES: list[tuple[str, str]] = [
    ("километров в час", "kmh"), ("километра в час", "kmh"), ("километр в час", "kmh"),
    ("kilometers per hour", "kmh"), ("kilometer per hour", "kmh"), ("km/h", "kmh"), ("kmh", "kmh"), ("kph", "kmh"), ("км/ч", "kmh"),
    ("метров в секунду", "mps"), ("метра в секунду", "mps"), ("метр в секунду", "mps"),
    ("meters per second", "mps"), ("meter per second", "mps"), ("m/s", "mps"), ("м/с", "mps"),
    ("миль в час", "mph"), ("мили в час", "mph"), ("миля в час", "mph"),
    ("miles per hour", "mph"), ("mile per hour", "mph"), ("mph", "mph"),
    ("миллиметр", "mm"), ("millimeter", "mm"), ("millimetre", "mm"), ("mm", "mm"), ("мм", "mm"),
    ("сантиметр", "cm"), ("centimeter", "cm"), ("centimetre", "cm"), ("cm", "cm"), ("см", "cm"),
    ("километр", "km"), ("kilometer", "km"), ("kilometre", "km"), ("km", "km"), ("км", "km"),
    ("метр", "m"), ("meter", "m"), ("metre", "m"),
    ("дюйм", "in"), ("inches", "in"), ("inch", "in"), ("in", "in"),
    ("фут", "ft"), ("feet", "ft"), ("foot", "ft"), ("ft", "ft"),
    ("ярд", "yd"), ("yard", "yd"), ("yd", "yd"),
    ("мил", "mi"), ("mile", "mi"), ("mi", "mi"),
    ("миллиграмм", "mg"), ("milligram", "mg"), ("mg", "mg"), ("мг", "mg"),
    ("килограмм", "kg"), ("kilogram", "kg"), ("kg", "kg"), ("кг", "kg"),
    ("грамм", "g"), ("gram", "g"),
    ("тонн", "t"), ("tons", "t"), ("ton", "t"),
    ("унци", "oz"), ("ounce", "oz"), ("oz", "oz"),
    ("фунт", "lb"), ("pound", "lb"), ("lbs", "lb"), ("lb", "lb"),
    ("миллилитр", "ml"), ("milliliter", "ml"), ("millilitre", "ml"), ("ml", "ml"), ("мл", "ml"),
    ("литр", "l"), ("liter", "l"), ("litre", "l"),
    ("галлон", "gal"), ("gallon", "gal"), ("gal", "gal"),
    ("пинт", "pt"), ("pint", "pt"),
    ("стакан", "cup"), ("cup", "cup"),
    ("килобайт", "kb"), ("kilobyte", "kb"), ("kb", "kb"), ("кб", "kb"),
    ("мегабайт", "mb"), ("megabyte", "mb"), ("mb", "mb"), ("мб", "mb"),
    ("гигабайт", "gb"), ("gigabyte", "gb"), ("gb", "gb"), ("гб", "gb"),
    ("терабайт", "tb"), ("terabyte", "tb"), ("tb", "tb"), ("тб", "tb"),
    ("байт", "b"), ("byte", "b"),
    ("цельси", "c"), ("celsius", "c"),
    ("фаренгейт", "f"), ("fahrenheit", "f"),
    ("кельвин", "k"), ("kelvin", "k"),
]


def _match_unit(fragment: str) -> str | None:
    text = fragment.strip().lower().replace("ё", "е")
    # Single-letter units need exact token match.
    tokens = re.findall(r"[а-яёa-z/]+", text)
    for alias, code in _UNIT_ALIASES:
        if " " in alias or "/" in alias:
            if alias in text:
                return code
        elif len(alias) <= 2:
            if alias in tokens:
                return code
        elif any(tok.startswith(alias) for tok in tokens):
            return code
    for tok in tokens:
        if tok in ("m", "м"):
            return "m"
        if tok in ("g", "г"):
            return "g"
        if tok in ("l", "л"):
            return "l"
        if tok in ("c", "с"):
            return "c"
        if tok in ("f", "ф"):
            return "f"
        if tok in ("k", "к"):
            return "k"
    return None


def _convert_temp(value: float, src: str, dst: str) -> float:
    if src == dst:
        return value
    c = value if src == "c" else ((value - 32.0) * 5.0 / 9.0 if src == "f" else value - 273.15)
    return c if dst == "c" else (c * 9.0 / 5.0 + 32.0 if dst == "f" else c + 273.15)


def convert_value(text: str, lang: str | None = None) -> tuple[float, str] | str:
    """
    Converts a unit expression ("100 kilometers to miles", "70 fahrenheit in celsius", "10 кг в фунты").
    Returns (converted_value, target_unit_code) or an error key ("unknown_units" | "incompatible").
    """
    if not text:
        return "unknown_units"
    lang = lang or app.lang
    s = _normalize_numbers(text, lang)
    s = re.sub(r"\b(?:минус|minus)\s+(\d)", r"-\1", s)

    # Protect compound Russian speed units ("километров в час", "метров в секунду") from the separator split.
    protected = re.sub(r"\bв\s+(час|секунду)\b", r"__в_\1__", s)
    parts = re.split(r"\b(?:to|into)\b", protected, maxsplit=1)
    if len(parts) != 2:
        parts = re.split(r"\b(?:в|во|in)\b", protected, maxsplit=1)
    if len(parts) != 2:
        return "unknown_units"
    left, right = (p.replace("__в_час__", "в час").replace("__в_секунду__", "в секунду") for p in parts)
    num_match = re.search(r"-?\d+(?:\.\d+)?", left)
    if not num_match:
        return "unknown_units"
    amount = float(num_match.group(0))
    src = _match_unit(left[num_match.end():])
    dst = _match_unit(right)
    if not src or not dst:
        return "unknown_units"

    src_cat, src_factor, *_ = _UNIT_DEFS[src]
    dst_cat, dst_factor, *_ = _UNIT_DEFS[dst]
    if src_cat != dst_cat:
        return "incompatible"
    if src_cat == "temp":
        return _convert_temp(amount, src, dst), dst
    return amount * src_factor / dst_factor, dst


def _unit_label(value: float, code: str, lang: str) -> str:
    _, _, en_one, en_many, ru_one, ru_few, ru_many = _UNIT_DEFS[code]
    if lang == "ru":
        if abs(value - round(value)) >= 1e-9:
            return ru_few
        return ru._plural(abs(round(value)), ru_one, ru_few, ru_many)
    return en_one if abs(value - 1.0) < 1e-9 else en_many


def can_convert(context: str = "", lang: str | None = None, **_) -> bool:
    return isinstance(convert_value(context, lang), tuple)


def can_calculate(context: str = "", lang: str | None = None, **_) -> bool:
    if can_convert(context, lang):
        return True
    try:
        return evaluate_expression(context, lang, require_op=True) is not None
    except ZeroDivisionError:
        return True
    except (ValueError, SyntaxError, OverflowError, TypeError):
        return False


@app.action(accepts=can_calculate)
def calculate(context="", **_):
    # If the user asked "посчитай 100 километров в мили", handle unit conversion directly too.
    converted = convert_value(context)
    if isinstance(converted, tuple):
        value, code = converted
        display, spoken = _format_number(value, app.lang)
        unit = _unit_label(value, code, app.lang)
        app.show(detail=f"{display} {code}")
        app.say(_t("converted", value=spoken, unit=unit))
        return

    try:
        result = evaluate_expression(context)
    except ZeroDivisionError:
        app.say(_t("div_zero"))
        return
    except (ValueError, SyntaxError, OverflowError, TypeError):
        app.say(_t("invalid"))
        return

    if result is None:
        app.say(_t("invalid"))
        return
    try:
        display, spoken = _format_number(result, app.lang)
    except (ValueError, OverflowError):
        app.say(_t("invalid"))
        return
    app.show(detail=display)
    app.say(_t("result", value=spoken))


@app.action(accepts=can_convert)
def convert_units(context="", **_):
    converted = convert_value(context)
    if isinstance(converted, str):
        app.say(_t(converted))
        return
    value, code = converted
    display, spoken = _format_number(value, app.lang)
    unit = _unit_label(value, code, app.lang)
    app.show(detail=f"{display} {code}")
    app.say(_t("converted", value=spoken, unit=unit))
