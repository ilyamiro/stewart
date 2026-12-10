"""
Minimal ctypes binding to libvosk.so shipped inside the installed `vosk` wheel.

Avoids importing `vosk/__init__.py`, which eagerly imports `requests`, `urllib3`, `tqdm`, `srt`,
and `urllib.request` for its unused model downloader (~170 ms and ~15 MB private RAM).
"""
import ctypes
import importlib.util
import os
import sys


def _load_libvosk():
    spec = importlib.util.find_spec("vosk")
    if spec is None or not spec.origin:
        raise ImportError("vosk package is not installed")
    dlldir = os.path.abspath(os.path.dirname(spec.origin))
    if sys.platform == "linux":
        lib_path = os.path.join(dlldir, "libvosk.so")
    elif sys.platform == "darwin":
        lib_path = os.path.join(dlldir, "libvosk.dyld")
    elif sys.platform == "win32":
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(dlldir)
        lib_path = os.path.join(dlldir, "libvosk.dll")
    else:
        raise TypeError("Unsupported platform")

    lib = ctypes.CDLL(lib_path)

    lib.vosk_set_log_level.argtypes = [ctypes.c_int]
    lib.vosk_set_log_level.restype = None

    lib.vosk_model_new.argtypes = [ctypes.c_char_p]
    lib.vosk_model_new.restype = ctypes.c_void_p
    lib.vosk_model_free.argtypes = [ctypes.c_void_p]
    lib.vosk_model_free.restype = None

    lib.vosk_spk_model_new.argtypes = [ctypes.c_char_p]
    lib.vosk_spk_model_new.restype = ctypes.c_void_p
    lib.vosk_spk_model_free.argtypes = [ctypes.c_void_p]
    lib.vosk_spk_model_free.restype = None

    lib.vosk_recognizer_new.argtypes = [ctypes.c_void_p, ctypes.c_float]
    lib.vosk_recognizer_new.restype = ctypes.c_void_p
    lib.vosk_recognizer_new_spk.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p]
    lib.vosk_recognizer_new_spk.restype = ctypes.c_void_p
    lib.vosk_recognizer_new_grm.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_char_p]
    lib.vosk_recognizer_new_grm.restype = ctypes.c_void_p
    lib.vosk_recognizer_free.argtypes = [ctypes.c_void_p]
    lib.vosk_recognizer_free.restype = None

    lib.vosk_recognizer_set_spk_model.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.vosk_recognizer_set_spk_model.restype = None

    lib.vosk_recognizer_accept_waveform.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.vosk_recognizer_accept_waveform.restype = ctypes.c_int
    lib.vosk_recognizer_result.argtypes = [ctypes.c_void_p]
    lib.vosk_recognizer_result.restype = ctypes.c_char_p
    lib.vosk_recognizer_partial_result.argtypes = [ctypes.c_void_p]
    lib.vosk_recognizer_partial_result.restype = ctypes.c_char_p
    lib.vosk_recognizer_final_result.argtypes = [ctypes.c_void_p]
    lib.vosk_recognizer_final_result.restype = ctypes.c_char_p
    lib.vosk_recognizer_reset.argtypes = [ctypes.c_void_p]
    lib.vosk_recognizer_reset.restype = None

    return lib


_lib = _load_libvosk()
_lib.vosk_set_log_level(-1)


def SetLogLevel(level: int) -> None:
    _lib.vosk_set_log_level(level)


class Model:
    def __init__(self, model_path: str):
        self._lib = _lib
        self._handle = _lib.vosk_model_new(os.fspath(model_path).encode("utf-8"))
        if not self._handle:
            raise RuntimeError("Failed to create a model")

    def __del__(self):
        handle = getattr(self, "_handle", None)
        if handle:
            self._handle = None
            self._lib.vosk_model_free(handle)


class SpkModel:
    def __init__(self, model_path: str):
        self._lib = _lib
        self._handle = _lib.vosk_spk_model_new(os.fspath(model_path).encode("utf-8"))
        if not self._handle:
            raise RuntimeError("Failed to create a speaker model")

    def __del__(self):
        handle = getattr(self, "_handle", None)
        if handle:
            self._handle = None
            self._lib.vosk_spk_model_free(handle)


class KaldiRecognizer:
    def __init__(self, *args):
        self._lib = _lib
        self._model = args[0] if args else None
        self._spk_model = None
        if len(args) == 2:
            self._handle = _lib.vosk_recognizer_new(args[0]._handle, float(args[1]))
        elif len(args) == 3 and isinstance(args[2], SpkModel):
            self._spk_model = args[2]
            self._handle = _lib.vosk_recognizer_new_spk(args[0]._handle, float(args[1]), args[2]._handle)
        elif len(args) == 3 and isinstance(args[2], str):
            self._handle = _lib.vosk_recognizer_new_grm(
                args[0]._handle, float(args[1]), args[2].encode("utf-8")
            )
        else:
            raise TypeError("Unknown arguments")
        if not self._handle:
            raise RuntimeError("Failed to create a recognizer")

    def __del__(self):
        handle = getattr(self, "_handle", None)
        if handle:
            self._handle = None
            self._lib.vosk_recognizer_free(handle)

    def SetSpkModel(self, spk_model: SpkModel) -> None:
        self._spk_model = spk_model
        self._lib.vosk_recognizer_set_spk_model(self._handle, spk_model._handle)

    def AcceptWaveform(self, data: bytes) -> int:
        res = self._lib.vosk_recognizer_accept_waveform(self._handle, data, len(data))
        if res < 0:
            raise RuntimeError("Failed to process waveform")
        return res

    def Result(self) -> str:
        return self._lib.vosk_recognizer_result(self._handle).decode("utf-8")

    def PartialResult(self) -> str:
        return self._lib.vosk_recognizer_partial_result(self._handle).decode("utf-8")

    def FinalResult(self) -> str:
        return self._lib.vosk_recognizer_final_result(self._handle).decode("utf-8")

    def Reset(self) -> None:
        self._lib.vosk_recognizer_reset(self._handle)
