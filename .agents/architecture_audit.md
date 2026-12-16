# Architecture audit

Of the code at `fb6f9c5` (2026-12-16); line numbers refer to it. Nothing here has been implemented yet. Delete a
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

### 1. A request does not own its conversation (effort M, risk medium)

`conversations.current` is one global, read at whatever moment code happens to need it, and opening a chat kills the
agent process (`plugins/antigravity/actions.py:159-165` → `session.stop()`).

Reproduced:
- The agent is working on a request and a new chat is opened: the request is killed, with its running command, and no
  answer appears. A click in the sidebar does this, and so does a phone message naming another chat
  (`app/phone.py:142-150`).
- A request queued in chat A, then a switch to chat B: it is answered in chat B, because `_key()` is read when the
  request runs (`actions.py:292`), not when it was made.

Replace with: fix the chat when the request arrives, and switch the agent's session only when the next request needs
another one.

```python
# before
_requests.submit(_answer, request, typed, message, taken)   # chat looked up later
# after
_requests.submit(_answer, Turn(text=request, chat=message["chat"], typed=typed, message=message))
app.conversations.add("assistant", chat=turn.chat, text=answer)
```

Delete the `_switch` subscription; `_answer` resumes `turn.chat`'s agent conversation if it is not the session's.

Gets worse: a long request keeps running in a chat that was left, so the app should show that.

### 2. Actions are fire-and-forget, and success is announced before it happens (effort S first step, L in full; risk medium)

`App.do()` submits to an 8-thread pool (`app/app.py:541`) and `handle()` speaks the confirmation at once
(`app.py:284-299`).

Reproduced:
- "Открой телеграм и закрой окно": closing started before opening had finished. `app/early.py` promises that commands
  run in the order they were said.
- A failing `close_window`: Stewart said «Окно закрыто, сэр» while the app showed an error.

Also:
- `play_song` and `find_video` can say "not found" and then "Done, sir": whether an action speaks is split between a
  `tts:` flag in YAML and the action's code.
- `_shown_early` is keyed by command, so the same command twice in one utterance overwrites itself.

Replace with: an action returns its outcome, only the dispatcher speaks, and one request's commands run in order.

```python
# before: the action speaks and shows through thread-locals; YAML says tts: true
app.show(detail="21°"); app.say(text)
# after
return Result(say=text, detail="21°")      # nothing returned = the command's fixed response
                                           # an exception = a spoken failure
```

This removes `tts`, `answered_by_current`, the thread-local `Shown` and the reply branches in `handle()`.

Cost: every action changes, and user plugins need an adapter. Confirmations wait for the action, so slow ones (song and
video search) must say "searching" and finish in the background. Keep the order within one request, never through one
global queue.

First step: chain a request's commands and speak from the completion callback.

### 3. Failures disappear (effort S, risk low)

Reproduced: if any `agent_notes` source raises (a locked `food.db`, say), the request gets no answer, no message and no
log line. `_answer` catches only `Stopped` and `SessionError` (`actions.py:310-317`), and nobody reads the future.

The same unread future is in `_lookups` and in `Server.submit` for the phone's requests. `EventLogger.publish`
(`api/events.py:25`) lets one subscriber's error break the publisher.

Replace with: one `submit_logged(executor, func, ...)`, a logging `try` around each notes source and each subscriber,
and "failed" said for any unexpected error of the agent.

### 4. A plugin cannot own its whole feature (effort M, risk low to medium)

Food, diary, SoundCloud and phone each added a module to `utils/`, a branch and a help line to `main.py`, and usually
entries in the agent plugin's `shown.yaml`; the git history shows it for each. A user's plugin cannot add a tool for the
agent at all. Five plugins repeat the same "split into words, `startswith(ABOUT)`, return notes" code. An unknown option
starts a second assistant (`main.py` tests `in sys.argv`).

Replace with:

```
plugins/food/  actions.py  cli.py  data.py  shown.yaml  manifest.yaml
  manifest: agent: {words: [съел, калори, ate], whole: [had]}
```

```python
# before: six `if "--food" in sys.argv:` blocks
# after
if sys.argv[1:2] and sys.argv[1].startswith("--"):
    run_tool(sys.argv[1][2:], sys.argv[2:])   # imports only that plugin's cli.py; unknown = error
```

A new tool then touches only its own folder. Keep the import lazy, so that tools still start fast.

Gets worse: a small discovery step replaces six explicit lines.

### 5. Commands and actions are identified by loose strings (effort M, risk low)

Reproduced: adding a command with an existing phrase silently replaces the other one (`api/commands.py:348-350`), so the
winner depends on the order plugins load. Actions are registered globally by function name (`api/app.py:87`), so two
plugins with a `status` function overwrite each other.

Also:
- Behaviour hangs on name sets spread around: `_REPEATABLE_ACTIONS`, `{"agent_stop", ..., "sleep"}`,
  `action != "launch_app"`, `"agent_stop" in self.api.actions`.
- The command id from YAML is thrown away.
- `app.py:249-258` repeats `Manager._command_spans` (`commands.py:816-830`), using its private `_split_between`.

Replace with: `Command` as a dataclass with `id="media.volume_up"` and flags from YAML (`repeatable`, `follow_up`),
actions namespaced by plugin, duplicates logged as errors, and `Manager.parse()` returning each command with its `said`,
context and `understood`, so that `App` stops recomputing them.

`App` can then move wake-word detection and follow-ups into two plain modules. The wake words are now listed in three
places (`app.py:381`, `app.py:557`, `recognition.py:496`).

### 6. Speech recognition: one class for three engines, and Whisper fails silently (effort S + M, risk medium)

#### Why Whisper does not work

1. **Silent fallback to nothing** (reproduced). When `faster-whisper` cannot load, for whatever reason, the exception is
   swallowed (`recognition.py:388`), `openai-whisper` is not installed, and `whisper-cli` is used without a model
   (`recognition.py:590`). It exits with an error that is discarded (`:594`), so every utterance is empty and nothing is
   logged: Stewart listens and never hears.
2. **An unfinished model download is not reported** (reproduced: that is one way into the first). The model is
   downloaded on first start, 1.5 GB for `medium`, with no progress shown; `main.py` waits 60 s and goes on.
3. **It is slow and on the listening thread** (reproduced). The packaged `ctranslate2` sees no CUDA device.
   `large-v3-turbo`, int8 on 16 threads, took 13-27 s for a two or three word phrase, during which the microphone is not
   read.
4. **The hints can take over the transcript** (reproduced with synthetic speech only, so it says nothing sure about a
   real voice). With the app's prompt and hotwords, `tiny` answered «открой телеграм» with «включи музыку» repeated
   dozens of times, and `large-v3-turbo` with «открой закрой закрой закрой». `temperature=0.0`
   (`recognition.py:551`) turns off faster-whisper's retry on such loops.

#### The structure behind it

`STT` branches on `backend` throughout, and callers probe it with `hasattr` (`app.py:70-75`, `main.py:199,232`). Whisper
has its own utterance segmentation (`recognition.py:727-761`), though `gigaam.Utterances` already does that, off the
listening thread.

Replace with:
- Now (S): one Whisper implementation, `faster-whisper`. Delete the `openai-whisper` and `whisper-cli` paths and
  `whisper-cpp` from `runtimeDeps`. A model that cannot be loaded is logged with its reason, said, and Vosk takes over,
  as with GigaAM. Say that a model is being downloaded.
- Then (M): `VoskRecognizer` and `UtteranceRecognizer(transcribe)` with the same `listen`, `partial`, `hearing` and
  `flush`. GigaAM and Whisper become two transcribe functions, and Whisper gets background transcription and partial
  transcripts.
- Then measure on recordings of a real voice whether the hotwords, the prompt, the corrector and the voice isolator
  help, and what a model small enough for the CPU gets right. Delete what does not pay.

Gets worse: nothing is left behind `faster-whisper`. Utterance recognition does not make a slow model faster.

Dead code to delete: `add_custom_word` / `add_vocabulary` (no caller), `_init_vad_background`, `map_words_to_indexes`,
`Runtime.clear`.

### 7. The key-value store and the speech queue (effort S, risk low)

- `api/runtime.py` keeps state (timers, the agent's conversation ids) in `~/.cache`, and ignores `STEWART_CACHE_DIR`.
- It overwrites the file in place (`:34`). `stop` is a `SIGKILL` (`app.py:640`), so one at the wrong moment can lose it
  all (not reproduced; neither was a race between threads).
- The `tts:<text>` → hash entries are redundant: the file's name is the hash of that key.
- `say()` starts a thread for each phrase (`speech.py:170`), so two can play in either order.

Replace with: an atomic JSON file in `USER_STATE_DIR` behind a lock (about 20 lines), a check for the sound file itself,
and one speaker thread with a queue.

### 8. Language handling (effort S)

Word lists are spread through `commands.py`, `app.py`, `patience.py`, `levels.py` and the plugins. With no third
language expected, moving them is not worth it. Two things are:

- `plugins/clock/actions.py:156-170` replaces the global `app.lang_utils` for a moment while other threads read it.
- `commands.py:811-814` guesses a function's signature by catching `TypeError`.

### 9. The desktop app reimplements the storage format (effort S to M, risk low)

`desktop/src/history.cpp` copies `api/conversations.py` (title truncation, the pin file, "running means stopped", the
200 message limit), kept in step by hand. A `stewart --history` helper, like `--settings`, would delete it.

Gets worse: the sidebar appears a little later while Stewart is not running, and needs `stewart` installed.

## Leave alone

- The matcher's algorithm: well tested, 0.25 ms over 404 commands. Matching a request three times costs nothing.
- The data-driven parts: plugin layout, `commands.yaml` with locales, the compositor table, the views of `shown.py`.
- `early.py` and `patience.py`: small and clear about their timing.
- The phone protocol (acks, request ids, file lock), `settings.py` as the only writer of the config, the Unix socket.
- An interface for agent backends: there is one. Build it when there is a second.

## Migration order

Each step leaves the project working. ★ is a quick win.

1. ★ Log and answer swallowed errors (3).
2. ★ Whisper fails loudly and has one implementation (6, now).
3. ★ Capture the chat per request and stop killing the agent on a chat switch (1).
4. ★ Run a request's commands in order and confirm after they finish (first step of 2).
5. ★ Small cleanups: delete the dead code (6); delete `check_text_mode_early` (`main.py:113-130`), which reads
   `text-mode: false  # not true` as true; remove the `lang_utils` swap and the `TypeError` probe (8); fix the store and
   the TTS cache (7).
6. Report duplicate phrases and actions, then command ids and `Manager.parse()` (5).
7. Move tools, agent topics and views into plugins (4).
8. Return results from actions, one plugin at a time behind an adapter (rest of 2).
9. Split the recognizers and measure Whisper's helpers (6). Remove `history.cpp` (9) if wanted.
