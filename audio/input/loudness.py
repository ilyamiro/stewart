"""How loud the voice is, the user's and Stewart's own, for showing it in the desktop app."""
import numpy as np

SAMPLE_RATE = 16000
BANDS = (80, 300, 700, 1400, 2800, 6000)  # Hz, the edges of the bands
QUIET, LOUD = -62.0, -22.0  # dB, shown as 0 and 1
STEP = 0.04  # seconds that each number of envelope() stands for


def bands(data: bytes) -> list:
    """The loudness of 16-bit mono audio from 0 to 1 in each of the five bands, the lowest first."""
    samples = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
    window = np.hanning(len(samples))
    power = np.abs(np.fft.rfft(samples * window)) ** 2 * 2 / (np.sum(window ** 2) * len(samples))
    edges = np.searchsorted(np.fft.rfftfreq(len(samples), 1 / SAMPLE_RATE), BANDS)
    level = 10 * np.log10(np.add.reduceat(power, edges)[:-1] + 1e-12)
    return [round(float(x), 2) for x in np.clip((level - QUIET) / (LOUD - QUIET), 0, 1)]


def envelope(samples: np.ndarray, rate: int) -> list:
    """How loud each STEP of a sound is, from 0 to 1, its loudest."""
    if samples.ndim > 1:
        samples = samples[:, 0]
    size = int(rate * STEP)
    steps = np.pad(samples, (0, -len(samples) % size)).reshape(-1, size)
    loud = np.sqrt(np.mean(steps ** 2, axis=1))
    return [round(float(x), 2) for x in loud / max(loud.max(initial=0), 1e-3)]
