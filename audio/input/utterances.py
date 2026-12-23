"""
Cuts whole utterances out of the microphone's sound, and has them transcribed on a thread of its own, for the recognizers
that take whole utterances (GigaAM, Parakeet, Whisper): the microphone must be read meanwhile. While the user speaks,
what was said so far is transcribed again and again, for the partial transcript. Once they fall silent that is done at
once, not after the pause that ends the utterance, so that by then the text is usually there.
"""
import collections
import logging
import time
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger("stt")

SAMPLE_RATE = 16000
LEAD = 0.35  # seconds kept from before the speech is noticed
SETTLED = 0.15  # seconds of silence after which what was said is transcribed
EVERY = 0.4  # seconds between partial transcripts, and at least twice the time one takes
LONGEST = 20.0  # seconds of an utterance, for the models take up to 25


class Utterances:
    """Utterances found in the sound given to hear(), each transcribed by `transcribe(pcm)`."""

    def __init__(self, transcribe, pause: float, shortest: float, partials: bool = True):
        """
        `pause`: seconds of silence that end an utterance; `shortest`: seconds of speech below which it is none;
        `partials`: whether the utterance in progress is transcribed while the user speaks, or only once they fall silent.
        """
        self._transcribe = transcribe
        self.partials = partials
        self._pause = pause
        self._shortest = shortest
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="utterances")
        self._lead = collections.deque()
        self.reset()

    def reset(self):
        """Forgets everything heard; transcripts still being made are dropped."""
        self._lead.clear()
        self._finals = collections.deque()
        self._begin(None)

    def _begin(self, audio):
        self._audio = audio  # of the utterance in progress, None if there is none
        self._speech = self._quiet = 0.0  # seconds of speech in it, and of silence at its end
        self._job = None  # its latest transcript
        self._job_speech = 0.0  # how much of the speech that covers
        self._job_time = 0.0
        self._partial = ""

    @property
    def hearing(self) -> bool:
        return self._audio is not None or bool(self._finals)

    @property
    def transcribing(self) -> bool:
        """Whether an utterance has ended whose transcript is still being made."""
        return bool(self._finals)

    @property
    def partial(self) -> str | None:
        """The transcript so far of the utterance in progress; None without partial transcripts."""
        return self._partial if self.partials else None

    def hear(self, data: bytes, voice: bool) -> list[str]:
        """Takes the next piece of sound, in which there is a `voice` or not, and returns the utterances transcribed."""
        seconds = len(data) / 2 / SAMPLE_RATE
        if self._audio is None and voice:
            self._begin(bytearray(b"".join(self._lead)))
            self._lead.clear()
        if self._audio is None:
            self._lead.append(data)
            while (len(self._lead) - 1) * seconds >= LEAD:
                self._lead.popleft()
        else:
            self._audio += data
            if voice:
                self._speech += seconds
                self._quiet = 0.0
            else:
                self._quiet += seconds
            if self._quiet >= self._pause or len(self._audio) / 2 / SAMPLE_RATE >= LONGEST:
                if self._speech >= self._shortest:
                    if self._job is None or self._job_speech < self._speech:
                        self._submit()
                    self._finals.append(self._job)
                self._begin(None)
            else:
                self._update_partial()

        texts = []
        while self._finals and self._finals[0].done():
            texts.append(self._finals.popleft().result()[0])
        return [text for text in texts if text]

    def _update_partial(self):
        wait = EVERY
        if self._job is not None:
            if not self._job.done():
                return
            self._partial, took = self._job.result()
            wait = max(EVERY, 2 * took)
        if self._job_speech < self._speech and (self._quiet >= SETTLED
                                                or self.partials and time.monotonic() - self._job_time >= wait):
            self._submit()

    def _submit(self):
        self._job = self._worker.submit(self._timed, bytes(self._audio))
        self._job_speech = self._speech
        self._job_time = time.monotonic()

    def _timed(self, pcm):
        started = time.monotonic()
        try:
            text = self._transcribe(pcm)
        except Exception:
            log.exception(f"Could not transcribe {len(pcm) / 2 / SAMPLE_RATE:.1f} s of speech")
            text = ""
        return text, time.monotonic() - started
