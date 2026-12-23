"""
Russian speech recognition with GigaAM v3 (RNN-T, https://huggingface.co/ai-sage/GigaAM-v3) on the CPU.

The model takes whole utterances, 0.1-0.3 s each, which utterances.Utterances cuts out.
"""
import logging
import os

import numpy as np

log = logging.getLogger("stt")

MODEL = "gigaam-v3-rnnt"
SAMPLE_RATE = 16000


def session_options():
    """onnxruntime's options for a model of onnx-asr (also Parakeet's)."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # idle threads must not burn the battery
    # Without it int8 models overflow on processors without VNNI, such as Zen 3, and transcribe nonsense or nothing.
    options.add_session_config_entry("session.x64quantprecision", "1")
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
