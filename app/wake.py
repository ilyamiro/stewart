"""
The wake words: the user's own (`settings.trigger.triggers`) and the ways Stewart's name is heard, and taking them out
of what was said.
"""
from api.commands import filler
from audio.input.corrector import fast_damerau_levenshtein

HEARD = ("стюарт", "стюард", "stewart", "steward", "stuart", "stewert")
EDGE_PUNCT = ",.!?;:—–-()[]{}\"'`~*"


def words(config) -> list:
    """The wake words of `config`, then those of HEARD, each once."""
    configured = config.get("settings", {}).get("trigger", {}).get("triggers") or []
    result = []
    for trigger in (*configured, *HEARD):
        clean = trigger.strip().lower()
        if clean and clean not in result:
            result.append(clean)
    return result


def heard(triggers) -> set:
    """The words of `triggers`."""
    return {word for trigger in triggers for word in trigger.split()}


def without(tokens, triggers) -> list:
    """`tokens` (api.commands.Token) but the words of `triggers`."""
    wake = heard(triggers)
    return [t for t in tokens if t.clean not in wake]


def remove(request, triggers, is_command) -> tuple:
    """
    (the wake word said, the request without it), or ("blank", "blank") if `request` has none. `is_command(word)`
    tells whether an interjection before the wake word is a command ("стоп, Стюарт").
    """
    req_clean = request.strip().lower()
    if not req_clean:
        return "blank", "blank"

    tokens = req_clean.split()
    if not tokens:
        return "blank", "blank"

    while len(tokens) > 1 and filler(tokens[0].strip(EDGE_PUNCT)):  # "э, привет, Стюарт, ..."
        if is_command(tokens[0]):
            break
        tokens = tokens[1:]

    if (len(tokens) >= 2 and tokens[0].strip(EDGE_PUNCT) == "stew"
            and tokens[1].strip(EDGE_PUNCT) in ("art", "ward", "ert")):
        tokens = ["stewart"] + tokens[2:]

    clean_tokens = [tok.strip(EDGE_PUNCT) for tok in tokens]

    # Check multi-word and single-word triggers on whole tokens (no substring hits inside words).
    for trigger in triggers:
        trig_words = trigger.split()
        tlen = len(trig_words)
        if tlen <= len(clean_tokens) and clean_tokens[:tlen] == trig_words:
            return trigger, _after(tokens[tlen:])

    for trigger in triggers:
        trig_words = trigger.split()
        tlen = len(trig_words)
        for i in range(1, len(clean_tokens) - tlen + 1):
            if clean_tokens[i:i + tlen] == trig_words:
                after = _after(tokens[i + tlen:])
                if after:
                    return trigger, after
                return trigger, _after(tokens[:i])

    first = clean_tokens[0]
    if first:
        for trigger in triggers:
            if " " in trigger:
                continue
            if abs(len(first) - len(trigger)) <= 2:
                d = fast_damerau_levenshtein(first, trigger, max_dist=2)
                if d <= 1 or (len(trigger) >= 6 and d <= 2):
                    return trigger, _after(tokens[1:])

    return "blank", "blank"


def _after(tokens: list) -> str:
    text = " ".join(tokens).strip().lstrip(EDGE_PUNCT).rstrip(",;:—–-").strip()
    return text if any(ch.isalnum() for ch in text) else ""
