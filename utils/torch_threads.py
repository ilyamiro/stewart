"""
Per-thread torch intra-op thread counts.

Torch fixes a thread's intra-op thread count when that thread first uses torch, starting from the value
any thread set most recently, and torch.set_num_threads() changes it for the calling thread only.
Silero VAD (a tiny model run on one 32 ms frame at a time) is fastest on one thread, while TTS is several
times faster on all of them, so each sets its own count on the threads it runs on.
"""
import threading

_local = threading.local()
_default = None


def default_count() -> int:
    """Torch's own default thread count. Called before anything lowers it (the VAD loader calls it first)."""
    global _default
    if _default is None:
        import torch
        _default = torch.get_num_threads()
    return _default


def use(count: int) -> None:
    """Runs torch on the calling thread with `count` intra-op threads."""
    if getattr(_local, "count", None) != count:
        import torch
        torch.set_num_threads(count)
        _local.count = count
