"""Shared level-adjustment parser for volume, brightness and similar 0-100 controls."""
import re

_MAX_WORDS = {
    "max", "maximum", "full",
    "максимум", "максимума", "максимуму", "максимальная", "максимальную", "максимальный", "максимальное",
    "предел", "предела", "полную", "полный",
}
_MIN_WORDS = {
    "min", "minimum",
    "минимум", "минимума", "минимуму", "минимальная", "минимальную", "минимальный", "минимальное",
    "ноль", "нуля", "нулю",
}
_HALF_WORDS = {"half", "половина", "половину", "половины", "половине", "половиной"}
_TO_WORDS = {"до", "to"}
_BY_WORDS = {"на", "by"}
_FILLER_BEFORE_NUM = {"the", "about", "around", "примерно", "около", "примерный"}


def _is_number_token(tok: str, lang_utils) -> bool:
    return tok.isdigit() or bool(lang_utils.find_num(tok))


def _preceding_preposition(tokens: list[str], idx: int) -> str | None:
    """Returns 'to' or 'by' if preceded by до/to or на/by right before token `idx`, else None."""
    j = idx - 1
    while j >= 0 and tokens[j] in _FILLER_BEFORE_NUM:
        j -= 1
    if j < 0:
        return None
    if tokens[j] in _TO_WORDS:
        return "to"
    if tokens[j] in _BY_WORDS:
        return "by"
    return None


def parse_level_change(mode: str, text: str, lang_utils, default_step: int = 25) -> tuple[str, int | None]:
    """
    Resolves `(effective_mode, value)` for a 0-100 level command (`mode` in 'up' | 'down' | 'set').
    - Whole-word extrema ("max"/"минимум") always set 100 or 0.
    - "до N" / "to N" turns up/down into an absolute "set" of N.
    - "на N" / "by N" keeps up/down as a relative change by N.
    - "на половину" / "by half" with up/down is a relative change of 50; "до половины" / "to half" or set is 50.
    - For "set" without any target value, returns ("set", None).
    """
    tokens = re.findall(r"[а-яёa-z]+|\d+", (text or "").lower().replace("ё", "е"))
    token_set = set(tokens)

    if token_set & _MAX_WORDS:
        return "set", 100
    if token_set & _MIN_WORDS:
        return "set", 0

    for i, tok in enumerate(tokens):
        if tok in _HALF_WORDS:
            prep = _preceding_preposition(tokens, i)
            if mode in ("up", "down") and prep != "to":
                return mode, 50
            return "set", 50

    numbers = lang_utils.find_num(text or "")
    num = max(0, min(100, numbers[0])) if numbers else None

    if num is not None and mode in ("up", "down"):
        first_num_idx = next((i for i, tok in enumerate(tokens) if _is_number_token(tok, lang_utils)), None)
        if first_num_idx is not None and _preceding_preposition(tokens, first_num_idx) == "to":
            return "set", num
        return mode, num

    if num is None and mode in ("up", "down"):
        return mode, default_step
    return mode, num
