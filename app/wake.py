"""
The wake words: the user's own (`settings.trigger.triggers`) and the ways Stewart's name is heard, taking them out of
what was said, and whether one is needed (`settings.trigger.trigger-mode`).
"""
import time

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


class Wake:
    """
    Whether what is heard is said to Stewart. With `trigger-mode` enabled a request has the wake word; timed, one with it
    makes it unneeded for `trigger-time` seconds; disabled, it is never needed.
    """

    def __init__(self, config, is_command):
        """`is_command(word)`: whether an interjection said before the wake word is a command ("стоп, Стюарт")."""
        self.config = config
        self._is_command = is_command
        self._until = 0.0  # the time.monotonic() until which, timed, it is not needed

    @property
    def mode(self) -> str:
        return self.config["settings"]["trigger"]["trigger-mode"]

    @property
    def needed(self) -> bool:
        return self.mode != "disabled" and time.monotonic() >= self._until

    def reset(self):
        """Needed again, if the mode wants it: the mode was changed."""
        self._until = 0.0

    def remove(self, text) -> tuple:
        """(the wake word said, `text` without it), or ("blank", "blank"): see remove()."""
        return remove(text, words(self.config), self._is_command)

    def called(self, text) -> bool:
        """Whether `text` has the wake word."""
        return self.remove(text)[0] != "blank"

    def request(self, text):
        """The request in a transcript, without the wake word; None while the wake word is needed and missing."""
        if not self.needed:
            return text
        _, request = self.remove(text)
        return None if request == "blank" else request

    def heard(self, text):
        """
        (the request in a whole utterance, whether the user certainly spoke to Stewart), or None if it was not said to
        Stewart; the wake word in it starts the time it is not needed, when timed.
        """
        if not self.needed:
            return text, self.mode == "timed" or self.called(text)  # timed: it was said before
        _, request = self.remove(text)
        if request == "blank":
            return None
        if self.mode == "timed":
            self._until = time.monotonic() + int(self.config["settings"]["trigger"]["trigger-time"])
        return request, True
