"""
How long to wait for more words once the user falls silent.

The speech recognition ends an utterance after about half a second of silence. That is right after "open files", but
in "Stewart… what is in my mail" or "find… a video about Rome" the user is only thinking. So what was heard is held
back for a while, and what is said meanwhile is added to it:
  - not at all if voice commands account for every word, or if it is a yes or no
  - `settings.patience` seconds if not: it may go on, and the agent should get all of it
  - UNFINISHED times that if it cannot be all: the wake word alone, or a last word that asks for another
"""
from api.commands import filler

UNFINISHED = 2.5
# How long a sound without words, such as noise, may put off the end.
MAX_NOISE = 1.5

ANSWERS = {"yes", "no", "yeah", "nope", "okay", "да", "нет", "ага", "не надо"}
# Words that sentences do not end with.
OPEN_WORDS = {
    "a", "an", "the", "and", "or", "but", "to", "of", "for", "from", "with", "about", "my", "if", "because",
    "и", "или", "а", "но", "в", "во", "на", "с", "со", "к", "ко", "от", "из", "для", "про", "о", "об", "по", "у", "за",
    "если", "чтобы", "потому", "мой", "моё", "мои", "ещё", "еще", "ну", "давай", "найди", "напиши", "расскажи", "скажи",
}


class Held:
    """What was said and not yet handled."""

    def __init__(self, app):
        self.app = app
        self.text = ""
        self._waited = 0.0
        self._patience = 0.0

    def add(self, text):
        """Adds what was heard, and decides how long to wait for more."""
        if self._is_called(text) and not self._is_called(self.text):
            self.text = ""  # other talk before the user turned to Stewart
        self.text = f"{self.text} {text}".strip()
        self._waited = 0.0
        self._patience = self._needed()

    def is_over(self, seconds, words, sound) -> bool:
        """
        Whether the user is done, after another `seconds` of listening in which they were in the middle of `words`,
        or there was at least a `sound` that may become some.
        """
        if not self.text or words:
            return False
        if self._patience:
            self._waited += seconds
        return self._waited >= self._patience + (MAX_NOISE if sound and self._patience else 0)

    def take(self) -> str:
        """What was held, which is then no longer held."""
        text, self.text = self.text, ""
        return text

    def _is_called(self, text) -> bool:
        """Whether `text` begins with the wake word (after optional leading fillers)."""
        tokens = (text or "").strip().lower().split()
        while len(tokens) > 1 and filler(tokens[0].strip(",.!?;:")):
            tokens = tokens[1:]
        if not tokens:
            return False
        head = " ".join(tokens[:2]) if len(tokens) >= 2 and tokens[0].strip(",.!?;:") == "stew" else tokens[0]
        return self.app.wake.called(head)

    def _needed(self) -> float:
        """Seconds of silence to wait for more words after the text held."""
        app = self.app
        patience = app.config["settings"]["patience"]
        request = app.wake.request(self.text)
        if request is None:  # not said to Stewart
            return 0.0
        trigger, rest = app.wake.remove(request)
        if trigger != "blank":
            request = rest
        if request in ANSWERS:
            return 0.0
        manager = app.api.manager
        tokens, matches = manager.match(request)
        if not tokens or tokens[-1].clean in OPEN_WORDS:
            return patience * UNFINISHED
        if manager.understood(tokens, matches, app.api.lang_utils.is_quantity) and not matches[-1][0].command.continues:
            return 0.0
        return patience
