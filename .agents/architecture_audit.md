# Architecture audit

Made of the code at `fb6f9c5` (2026-12-16). Every finding is fixed; what was decided is in `ARCHITECTURE.md`. Not
audited: the language helpers, `calc`, the hardware and battery plugins, the Whisper corrector, most of the QML and the
rendering C++. Whisper was measured on synthetic speech, not on a real voice.

## Leave alone

- The matcher's algorithm: well tested, 0.25 ms over 404 commands. Matching a request three times costs nothing.
- The data-driven parts: plugin layout, `commands.yaml` with locales, the compositor table, the views of `shown.py`.
- `early.py` and `patience.py`: small and clear about their timing.
- The phone protocol (acks, request ids, file lock), `settings.py` as the only writer of the config, the Unix socket.
- An interface for agent backends: there is one. Build it when there is a second.
