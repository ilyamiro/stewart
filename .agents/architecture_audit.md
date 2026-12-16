# Architecture audit

Of the code at `fb6f9c5` (2026-12-16); line numbers refer to it. What is here is still open. Delete a
finding once it is fixed.

"Reproduced" means run in the test suite's temporary environment; anything else comes from reading the code. The core
Python was read in full. Not audited: the language helpers, `calc`, the hardware and battery plugins, the Whisper
corrector, most of the QML and the rendering C++. All 314 tests passed.

Decisions that shape the recommendations: a third language is not expected, and Whisper stays.

## Verdict

The foundations are sound: commands are data, plugins are self-contained folders, clients talk over a small protocol.
The weak part is what happens **between recognising a request and finishing it**. No object represents "this request",
so its conversation, order, outcome and spoken reply live in globals, thread-locals and hand-set flags. That is the
biggest structural risk, and it already causes bugs.

## Findings, by impact

### 5. Commands and actions: what is left (effort S, risk low)

Commands have ids, flags (`repeatable`, `follow_up`) and their plugin's actions; duplicates are logged; `Manager.parse()`
gives each command's part of the request; the wake words and follow-ups are modules. Left:

- `plugins/antigravity/actions.py` still names actions: those it never takes when understood (`agent_stop`, `stop`,
  `sleep`, ...) and `launch_app` for its list of programs.
- `understood` is still computed by `App`, with the tokens of the commands run early taken out.

### 6. Speech recognition: Whisper (effort M, risk medium)

Whisper now has one implementation (`audio/input/whisper.py`), is transcribed off the listening thread by
`gigaam.Utterances`, says when its model downloads or cannot be loaded (Vosk then listens), and decodes again when a
transcript repeats itself. What is left:

- The packaged `ctranslate2` sees no CUDA device, so Whisper runs on the CPU: `large-v3-turbo` took 13-27 s a phrase.
- The hints may take over the transcript (reproduced with synthetic speech only): with the app's prompt and hotwords,
  `tiny` answered «открой телеграм» with «включи музыку» repeated dozens of times. Measure on recordings of a real voice
  whether the hotwords, the prompt, the corrector and the voice isolator help, and what a model small enough for the
  CPU gets right. Delete what does not pay.

`STT` is split into `VoskRecognizer` and `UtteranceRecognizer`; what is left needs a real voice and a graphics card.

## Leave alone

- The matcher's algorithm: well tested, 0.25 ms over 404 commands. Matching a request three times costs nothing.
- The data-driven parts: plugin layout, `commands.yaml` with locales, the compositor table, the views of `shown.py`.
- `early.py` and `patience.py`: small and clear about their timing.
- The phone protocol (acks, request ids, file lock), `settings.py` as the only writer of the config, the Unix socket.
- An interface for agent backends: there is one. Build it when there is a second.

## Migration order

Each step leaves the project working.

9. Measure Whisper's helpers on recordings of a real voice (6).
