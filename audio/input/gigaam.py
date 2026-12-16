"""
Russian speech recognition with GigaAM v3 (RNN-T, https://huggingface.co/ai-sage/GigaAM-v3) on the CPU.

The model takes whole utterances, 0.1-0.3 s each, so Utterances cuts them out by their silences and has them
transcribed on a thread of its own: the microphone must be read meanwhile. While the user speaks, what was said so far is
transcribed again and again, for the partial transcript. Once they fall silent that is done at once, not after the
pause that ends the utterance, so that by then the text is usually there.
"""
import collections
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

log = logging.getLogger("stt")

MODEL = "gigaam-v3-rnnt"
SAMPLE_RATE = 16000
LEAD = 0.35  # seconds kept from before the speech is noticed
SETTLED = 0.15  # seconds of silence after which what was said is transcribed
EVERY = 0.4  # seconds between partial transcripts, and at least twice the time one takes
LONGEST = 20.0  # seconds of an utterance, for the model takes up to 25


def session_options():
    """onnxruntime's options for a model of onnx-asr (also Parakeet's)."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # idle threads must not burn the battery
    return options


def load():
    """Returns the function that transcribes 16 kHz 16-bit mono PCM. The model is downloaded (225 MB) the first time."""
    import onnx_asr

    log.info(f"Loading {MODEL} (downloaded on first use)")
    model = onnx_asr.load_model(MODEL, quantization="int8", sess_options=session_options(),
                                providers=["CPUExecutionProvider"])

    def transcribe(pcm: bytes) -> str:
        return model.recognize(np.frombuffer(pcm, np.int16).astype(np.float32) / 32768, sample_rate=SAMPLE_RATE).strip()

    transcribe(bytes(SAMPLE_RATE * 2))  # the first run is slower
    return transcribe


class Utterances:
    def __init__(self, transcribe, pause: float, shortest: float, partials: bool = True):
        """
        `pause`: seconds of silence that end an utterance; `shortest`: seconds of speech below which it is none;
        `partials`: whether the utterance in progress is transcribed while the user speaks, or only once they fall silent.
        """
        self._transcribe = transcribe
        self._partials = partials
        self._pause = pause
        self._shortest = shortest
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gigaam")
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
    def partial(self) -> str | None:
        """The transcript so far of the utterance in progress; None without partial transcripts."""
        return self._partial if self._partials else None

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
                                                or self._partials and time.monotonic() - self._job_time >= wait):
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
