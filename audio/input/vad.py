"""
Silero VAD (v5) run through ONNX Runtime.

Called like the TorchScript model it replaces: one 512-sample float32 frame of 16 kHz audio in, the speech
probability out. The model is stateful: it carries a recurrent state and the last 64 samples of the
previous frame from call to call, until reset_states().
"""
import numpy as np

SAMPLE_RATE = 16000
CONTEXT = 64


class SileroVAD:
    def __init__(self, path: str):
        import onnxruntime as ort
        # A tiny model run on one 32 ms frame at a time: fastest on one thread.
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self._session = ort.InferenceSession(path, sess_options=opts, providers=["CPUExecutionProvider"])
        self._sr = np.array(SAMPLE_RATE, dtype=np.int64)
        self.reset_states()

    def reset_states(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, CONTEXT), dtype=np.float32)

    def __call__(self, frame: np.ndarray, sr: int = SAMPLE_RATE) -> float:
        x = np.concatenate([self._context, np.asarray(frame, dtype=np.float32).reshape(1, -1)], axis=1)
        out, self._state = self._session.run(None, {"input": x, "state": self._state, "sr": self._sr})
        self._context = x[:, -CONTEXT:]
        return float(out[0, 0])
