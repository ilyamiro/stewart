"""
Listening while Stewart sleeps, for as little memory and work as possible: the speech recognition model is not loaded.
In silence only the voice activity detection runs; speech goes to Vosk's small model (Spotter), which only knows
Stewart's name, the words of the commands and words that sound like the name. It is quick but not certain, so once it
hears the name the real model is loaded, and hears all of what was said from its beginning: Stewart is only called if
that finds the wake word too. The user can go on talking meanwhile, nothing of it is lost.
"""
import collections
import json
import logging


log = logging.getLogger("stt")

VOICE = 0.3  # how certain it must be that a sound is speech
LEAD = 0.5  # seconds kept from before the speech is noticed
QUIET = 0.7  # seconds of silence that end what was said
KEPT = 6.0  # seconds of what was said before the name that are kept
SURE = 3  # chunks in a row, 64 ms each, that the name has to be heard in: it often appears and vanishes again
# How many times likelier the name is than any other word. Of 55 requests in Russian with loud noise it was heard in 19
# with 1 and in 54 with 300, while 8 % of what else was said, much of it like the name, was taken for it, which the real model then sees.
WEIGHT = 300
# Words that sound like the name, which would always be taken for it if they were not known too.
NEAR = {
    "ru": "старт старта стар стара старый старте стартуем стартует смарт стаёт стают стоит стоят стоять стой стул стол "
          "стук стаж стандарт студент студия статуя статус статья стать стал сталь странная страна страх страт сутки "
          "стюардесса устарел ставить ставь сто арт март азарт сюда суть тут театр квартал стёр спорт сорт рестарт",
    "en": "start starts started star stars stare stir store stewed stew student students stupid statue state status "
          "standard stood still stay studio street straight stuff story steer smart square squirt spurt quart toward "
          "towards reward art heart hurt dirt shirt short sort sport support court store stored steward's stalwart it "
          "restart stark storage steep stop step"}


class Spotter:
    """Finds the wake words in speech with Vosk's small model."""

    def __init__(self, lang: str, vad, triggers, words, recognizer):
        """
        `vad(data)`: how certainly there is speech in it; `words`: those of the commands; recognizer(lang, grammar) makes
        Vosk's.
        """
        self._vad = vad
        triggers = list(triggers)
        self._triggers = [f" {trigger} " for trigger in triggers]
        said = {word for trigger in triggers for word in trigger.split()}
        others = ({word for word in words if len(word) > 2} | set(NEAR.get(lang, "").split())) - said
        self._recognizer = recognizer(lang, json.dumps([*triggers * WEIGHT, *sorted(others), "[unk]"],
                                                             ensure_ascii=False))
        self.reset()

    def reset(self):
        self._recognizer.Reset()
        self._heard = collections.deque()  # what is being said, chunk by chunk
        self._speech = False
        self._quiet = 0.0
        self._times = 0

    def take(self) -> list:
        """What was said until now, in chunks; it is then forgotten."""
        heard = list(self._heard)
        self.reset()
        return heard

    def hear(self, data: bytes) -> bool:
        """Takes the next piece of sound; whether the name has now been heard in what is being said."""
        seconds = len(data) / 2 / 16000
        voice = self._vad(data) > VOICE
        self._heard.append(data)
        while len(self._heard) * seconds > (KEPT if self._speech else LEAD):
            self._heard.popleft()
        if not self._speech:
            if not voice:
                return False
            self._speech = True
            feed = list(self._heard)
        else:
            feed = [data]
        self._quiet = 0.0 if voice else self._quiet + seconds
        for chunk in feed:
            if self._recognizer.AcceptWaveform(chunk):
                self._times = 0
                if self._named(self._recognizer.Result()):
                    return True
            else:
                self._times = self._times + 1 if self._named(self._recognizer.PartialResult()) else 0
                if self._times >= SURE:
                    return True
        if self._quiet >= QUIET:
            if self._named(self._recognizer.FinalResult()):
                return True
            self.reset()
        return False

    def _named(self, result: str) -> bool:
        text = next(iter(json.loads(result).values()), "")
        return any(trigger in f" {text} " for trigger in self._triggers)


class SleepingRecognizer:
    """
    What STT listens with while Stewart sleeps. listen() only gives what was said to Stewart; `awake` is then the
    recognizer with the model loaded, which has perhaps already heard the beginning of what is said next.
    """

    hearing = False

    def __init__(self, spotter: Spotter, wake, rest, called):
        """
        wake() starts loading the model and returns its recognizer, rest() lets go of it again, and called(text) tells
        whether there is a wake word in a transcript.
        """
        self._spotter = spotter
        self._wake = wake
        self._rest = rest
        self._called = called
        self.awake = None

    def listen(self, data) -> list:
        if self.awake is not None:
            chunks = [data]
        elif self._spotter.hear(data):
            log.info("The wake word may have been said: loading the speech recognition")
            self.awake = self._wake()
            chunks = self._spotter.take()
        else:
            return []
        texts = [text for chunk in chunks for text in self.awake.listen(chunk)]
        while texts and not self._called(texts[0]):
            texts.pop(0)
        if texts:
            return [" ".join(texts)]
        if not self.awake.hearing:
            self._sleep_on()
        return []

    def _sleep_on(self):
        self.awake = None
        self._rest()

    def reset(self):
        self._spotter.reset()
        if self.awake is not None:
            self._sleep_on()

    def partial(self):
        return ""

    def set_vocabulary(self, manager, triggers):
        """The Spotter is made with them."""

    def switch_to_restricted(self, grammar_source):
        return None

    def switch_to_unrestricted(self):
        return None
