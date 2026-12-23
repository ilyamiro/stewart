# Stewart Architecture & Agent Guide

This document is the architectural manifest for **Stewart**. It provides context, build instructions, and design patterns for future AI agents and developers.

---

## 1. High-Level Overview

Stewart is an extensible, low-latency voice assistant for Linux desktop environments with local neural speech processing (STT and TTS) and modular command plugins.

```
                          ┌──────────────────────────┐
                          │   main.py (Boot & BLAS)  │
                          └─────────────┬────────────┘
                                        │
                 ┌──────────────────────┴──────────────────────┐
                 ▼                                             ▼
  ┌─────────────────────────────┐               ┌─────────────────────────────┐
  │   Startup Audio Thread      │               │   STT Init & Pre-Warm       │
  │   Plays startup.wav &       │               │   faster-whisper / Vosk     │
  │   cached greeting (<2ms)    │               │   (Vosk if it cannot load)  │
  └─────────────────────────────┘               └──────────────┬──────────────┘
                                                               │
                                                               ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                            App (app/app.py)                                 │
│                                                                             │
│  - Audio Stream: Reads 1024-sample mono PCM chunks (PyAudio @ 16kHz)        │
│  - Voice Activity Detection: Silero VAD, ONNX (audio/input/models/silero_vad.onnx)
│  - Pause Buffering: pause_threshold (0.6s) prevents mid-sentence cutoffs   │
│  - Wake-Word Detection: app/wake.py's Wake handles 'стюарт', 'stewart'      │
│  - Command Matching: Manager.find() parses commands and synonyms            │
│  - Action Execution: Runs plugin actions (app.actions) in a thread pool    │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           AppAPI (api/core.py)                              │
│                                                                             │
│  - Config (utils/config.py): config.yaml + user overrides + language file   │
│  - Plugins (api/plugins.py): loads plugins/*, their actions and commands    │
│  - Services: desktop (api/services/desktop.py), mpv audio (.../audio.py)    │
│  - Speech (api/speech.py) → audio/tts/:                                     │
│      • English (en)           -> Linnet 35M (audio/tts/linnet.py)
│      • Russian (ru)           -> Silero v5_6_ru via voicesynth ONNX (silero.py)
│  - Audio Cache: ~/.cache/stewart/tts/<engine>|<hash>.wav                    │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Building and Running

- `default.nix` builds the package (`nix-build` → `./result/bin/stewart`); its version comes from `pyproject.toml`.
- `shell.nix` is a dev shell with exactly the package's Python dependencies and runtime tools:
  ```bash
  nix-shell --run "python main.py --text-mode"   # text input
  nix-shell --run "python main.py"               # voice
  ```
- Whisper on an NVIDIA card needs CTranslate2 built with CUDA, which is unfree and is compiled on the first build:
  `callPackage ./default.nix { cuda = true; }`, or `NIXPKGS_ALLOW_UNFREE=1 nix-shell --arg cuda true`.
- New Python dependency: add it to `pyproject.toml` `dependencies` and to `propagatedBuildInputs` in `default.nix`.
  New system tool: add it to `runtimeDeps` in `default.nix`.

- Tests: `python -m unittest discover -s tests -t .` in `nix-shell` (they use temporary config and cache directories and run no system commands).

---

## 3. Speech Subsystems

### A. Speech-to-Text (STT) — `audio/input/recognition.py`
- **Supported Backends**: `vosk` (Kaldi, streaming), `gigaam` (GigaAM v3 through `onnx-asr`, Russian only), `parakeet`
  (NVIDIA Parakeet TDT 0.6B v3 through `onnx-asr`, English and Russian: `audio/input/parakeet.py`) and `whisper`
  (`faster-whisper`, the only Whisper implementation: `audio/input/whisper.py`). A model that cannot be loaded is logged
  with its reason and said (`answers.stt_failed`), and Vosk listens instead; GigaAM with another language than Russian
  is Vosk too. A Parakeet or Whisper model not downloaded yet is said to be downloading (`answers.stt_downloading`), and
  the microphone waits for it.
- **Recognizers**: `STT` holds the microphone and Silero VAD and hands the audio to `VoskRecognizer` (which
  transcribes as it hears, behind a VAD gate, and has the grammar modes and the speaker check) or to
  `UtteranceRecognizer` (GigaAM's, Parakeet's or Whisper's transcribe function, see `utterances.Utterances`). Both have `listen()`,
  `hearing`, `partial()` and `reset()`.
- **GigaAM, Parakeet and Whisper** (`utterances.Utterances`): transcribe whole utterances on their own thread, as soon as the user
  falls silent, so that the text is ready when `pause_threshold` ends the utterance; the one in progress again and
  again for the partial transcript, except Whisper on a processor, where a transcript takes seconds.
- **Recognition Strength Presets** (`audio.stt.strength` in `config.yaml`):
  - `low` / `fast`: `tiny` model, greedy decoding (`beam_size: 1`)
  - `medium`: `base` model, beam search (`beam_size: 2`)
  - `high` (default): `small` model, precision beam search (`beam_size: 5`)
  - `ultra`: `large-v3` model, precision beam search (`beam_size: 5`)
  *(Explicit `model` and `beam_size` keys in `config.yaml` take priority over presets).*
- **What Whisper is told** (measured 2026-12-16 on 20 Russian requests in five synthetic voices, clean and with echo and
  noise; not on a real voice): only the wake word, as its prompt, and `corrector.py` then aligns near-misses with the
  words of the commands. Requests understood, of 100, and the median time of one:

  | | clean | noisy | RTX 3050 Laptop | processor |
  |---|---|---|---|---|
  | GigaAM | 96 | 96 | - | 0.1 s |
  | `tiny` | 72 | 34 | 0.04 s | 0.4 s |
  | `base` | 91 | 65 | 0.06 s | 0.8 s |
  | `small` | 92 | 84 | 0.2 s | 2.7 s |
  | `medium` | 98 | 96 | 0.5 s | 8.5 s |
  | `large-v3-turbo` | 100 | 98 | 0.6 s | 12 s |

  Do not give it the words of the commands as `hotwords`: `tiny` then understood 0 and `base` 11, `large-v3-turbo` fell
  to 83 with noise, and some transcripts took 8-27 s. A voice isolator in front of it made no difference.
- **Parakeet** (measured the same way, and on the same 20 requests in English in five Piper voices): 98 clean and 97 noisy
  of 100 in Russian, 98 and 94 in English, 0.24 s each on the processor. Whisper on the English ones: `small` 91 and 83
  on the card, `medium` 91 and 91, `large-v3-turbo` 94 and 82. It writes punctuation, writes what follows the wake word
  as a story ("Stewart turned down the volume and opened Telegram") and mishears the wake word ("Dewart"):
  `parakeet.py` takes the punctuation away and `corrector.py` puts back the commands' words, which took English from
  92 and 90 to 98 and 94, and Russian from 96 and 96 to 98 and 97.
  It runs on onnxruntime's CPU provider: OpenVINO's, which onnxruntime prefers, took 8.6 GB and 8 s to load it, the CPU's
  takes 1.4 GB and 1.2 s, from a copy optimized for this processor that is made the first time (`~/.cache/stewart/parakeet`,
  680 MB). `session.x64quantprecision` (`gigaam.session_options()`) must stay on: without it int8 models overflow on
  processors with AVX2 but no VNNI, and transcribe nonsense or nothing.
- **Asleep** (`audio/input/asleep.py`): Stewart starts asleep (`start-up.asleep`) and falls asleep after
  `settings.inactivity-threshold` seconds without a request or an answer; then only its name wakes it, whatever the
  `trigger-mode`. The model of the speech recognition, the voice and the agent's process are not loaded meanwhile:
  250 MB and 1 % of a core instead of 1.9 GB (measured 2026-12-23).
  - `STT.rest()` puts a `SleepingRecognizer` in the place of the recognizer. In silence only the VAD runs. Speech goes to
    Vosk's small model held to a grammar of the name, the words of the commands and words like the name (`NEAR`); the name
    is listed `WEIGHT` times, which makes it likelier. Once that hears the name the real model is loaded, gets all of
    what was said, and only if it finds the wake word too does `App.wait_for_wake()` return, with the request said along.
  - Measured on 55 requests and 90 other sentences in each language, in ten synthetic voices, many with words like the
    name ("старт, открой телеграм"): called by 54 of 55 in Russian, 55 quiet, 47 with loud noise (5 dB), 53 of 55 in
    English with that noise, and never by the others. Without `WEIGHT` it was 21 in Russian with less noise.
  - What the real model may write for the name is `corrector.NAME`, not an edit distance, by which "старт", "smart" and
    "square" were the name too.
  - `app.asleep` tells plugins, and a "status" event with `mic` "asleep" or "listening" of each change.
- **Pause & Cutoff Protection**:
  - `pause_threshold`: Number of seconds of silence required to end an utterance (default: `0.6s`). This allows natural pauses between words (300ms–600ms) without fragmenting sentences.
  - `vad_threshold`: Silero VAD threshold (default: `0.5`).
  - Pre-buffer: 350ms of audio preceding voice onset is preserved to avoid clipping initial consonants.
- **Early Execution** (`app/early.py`, `settings.early-execution`, with Vosk, GigaAM and Parakeet): from the partial transcript, a command
  runs before the utterance ends once what follows it can only be another command (the next command is complete, or
  the next two words begin one). The last command and free-text (`continues`) commands wait for the end; a decision
  must be repeated by a newer partial transcript, and commands must account for all said until then ("I think something is
  wrong with the volume" runs none); speech is held (`Speech.hold/release`) until the user stops talking.
- **Patience** (`app/patience.py`, `settings.patience`): the recognizer's silence only ends a request at once if voice
  commands account for all of it. Other speech is held for `patience` seconds (longer after the wake word alone or an
  unfinished sentence), and what is said meanwhile is added to it, also while it is still being transcribed.
- **Stewart's own voice** (`Speech.deaf`): while its sound plays the microphone is taken for silent, so that it does not
  hear itself, but only if the sound reaches the microphone: not in headphones or when muted
  (`playback.reaches_microphone()`, asked of `pactl` for each sound). While the voice is still being synthesized
  (`is_speaking`, but not yet `deaf`) it listens. What the user had said before the sound began is handled.
- **Free speech for request handlers**: Vosk's restricted grammar turns every word outside the command vocabulary
  into one inside it ("создай файл идеи" → "удали файлы иди"). When a plugin registers a request handler
  (section 6), `App.listen()` therefore starts Vosk unrestricted, whatever `speech-mode-restricted` says,
  and the "restricted mode" voice command is refused.
- **No PyTorch**: VAD and both TTS engines run on ONNX Runtime. The VAD session (`audio/input/vad.py`) uses one thread.

### B. Text-to-Speech (TTS) — `audio/tts/`
- **Dual Engine Architecture**:
  - `audio/tts/synthesis.py`: Core `TTS` class. With `engine: supertonic`, English uses Supertonic's original English-only 66M model (`supertonic` package, voices `M1`–`M5`, `F1`–`F5`; downloaded to `~/.cache/supertonic/`). Auto-routes Russian speech to `SileroTTS`.
  - `audio/tts/linnet.py`: `LinnetTTS`, the default for English, a voice per `sex`, downloaded to `~/.cache/huggingface/`.
    It streams: measured 2026-12-23 on the processor, the first sound came after 20-50 ms, where Supertonic took 0.6 s for
    "Done, sir." (0.24 s with 4 threads instead of one per core), and seconds beside the speech recognition. It has no speed.
  - `audio/tts/silero.py`: `SileroTTS` engine using Silero `v5_6_ru` through `voicesynth`'s ONNX backend (48 kHz). Auto-downloads to `~/.cache/voicesynth/onnx/`.
- **Russian Speakers**: `aidar`, `baya`, `kseniya`, `xenia`, `eugene`. Default user voice is `eugene`.
- **Speaker Fallback**: If an invalid or foreign voice name is supplied, `SileroTTS` automatically falls back to a valid Russian speaker, preventing `ValueError` crashes.
- **TTS Caching**: Audio clips are hashed using `engine={engine}|{text}|prosody={prosody}|speaker={speaker}` and stored in `~/.cache/stewart/tts/<hash>.wav` to eliminate engine collision: a phrase is cached when its file exists.
- **One speaker**: `say`, `say_sync` and `play_sound` queue their sound for one speaker thread, so sounds play in the
  order asked for and never overlap; `say` does not wait for it, so the agent works on the next request while its last
  answer is being said.
- **Silent mode** (`audio.tts.enable` off, or "беззвучный режим" / "silent mode"): what is said is only shown, and no
  voice is loaded; turned off while Stewart runs, the voice is let go of. Asleep, it is after `speech.KEPT` seconds
  without speaking, and loaded again when something is said, such as a timer.
- **Warm-up**: both engines synthesize a throwaway phrase right after loading, so the first answer does not pay
  the ~0.6–1 s first-synthesis cost.
- **Playback** (`audio/tts/playback.py`): one shared PortAudio instance (also the microphone's) plays sound within
  milliseconds; pw-play / paplay / aplay / mpv are the fallback. A spoken text of several sentences is synthesized
  sentence by sentence while the previous ones play (`join_sentences` keeps the engine's pauses between them).

---

## 4. Configuration & Localization

### Starting with the Computer
"Start with the computer" in the settings (off by default) has `utils/autostart.py` write a systemd user service of the
graphical session, `~/.config/systemd/user/stewart.service`, and enable it. It runs the `stewart` that the desktop app's
Start button does. The setting is not kept in `config.yaml`: it is whether the service is enabled. The desktop app
connects to that Stewart when it is opened. Only one Stewart listens: a second one ends at once.

### The Language
`utils/config.py:load_lang()`: the `STEWART_LANG` environment variable, then `--lang <code/name>` / `-l`, then
`lang.prefix` of the user's `config.yaml` (written by the settings and `stewart --set-lang`) over the bundled one.
`normalize_lang()` there maps `russian`, `русский` to `ru` and `english`, `eng` to `en`. A `lang.txt`, where it was kept
before, is moved into `config.yaml` once.
"Переключи язык" / "switch languages" (or "to English") stores it and restarts Stewart (`App.restart()`) once the request
is done, awake: `STEWART_AWAKE` tells the new process. It listens again after about a second, or once it has said so.

### Configuration Files
- System defaults: `config/config.yaml` (plugin settings live under `plugins.<plugin name>`)
- User overrides: `~/.config/stewart/config.yaml` (or `$STEWART_CONFIG_DIR`)
- The desktop app changes these files (section 8); they can still be edited by hand. `config/settings.yaml` describes
  each setting for it: a key added to `config.yaml` needs an entry there (a test checks this).
- Language files: `config/langs/<lang>.yaml` — `specifications` (triggers, STT), `answers`, and the
  phrases of the built-in commands (`repeat`, `stop`, `sleep`, `language`, `silent` and others; their data is in
  `config/commands.yaml`, see section 6). The user changes `specifications` in `config.yaml`, under
  `specifications.<lang>`.
- User command phrases: `~/.config/stewart/commands/<lang>.yaml` — per plugin (`core` for the built-in
  commands), entries shaped like a locale file's `commands`, merged into them: lists are extended (more
  phrases, synonyms, responses, links), other values replaced. An entry with its own `action` adds a command.
  ```yaml
  desktop:
    open_app:
      phrases: [launch]               # "launch terminal", "launch browser", ...
      links: {browser: [web browser]}
  ```

---

## 5. Project Layout

```
main.py              CLI entry: arguments, startup sound/greeting, STT init
app/app.py           App: listening (listen(), or type_in() in text mode), command matching, action dispatch, built-in
                     actions
app/greeting.py      the start-up greeting, with the part of the day and the weather
app/wake.py          the wake words, and taking them out of what was said
app/follow_up.py     short follow-ups to the last command ("ещё", "и телеграм")
app/server.py        the Unix socket the desktop app connects to
app/phone.py         the phone app's connection over Tailscale (see section 9)
desktop/             the desktop app (C++ and QML, see section 8)
gui/                 the terminal: gui/terminal.py prints the conversation's messages as they come (or animation.py draws it)
api/                 AppAPI (`from api import app`, built when first asked for) and its services
  core.py            AppAPI, the facade: lang, config, actions registry, say(), plugin loading
  commands.py        Command / Manager: fuzzy multi-command matching
  plugins.py         plugin loader
  speech.py          TTS with on-disk phrase cache
  locales.py         per-plugin translated strings
  shown.py           what the desktop app shows of what was done: "Opened app: Telegram", its icon and a preview
  events.py          the session's requests (for "repeat"), and live events for the desktop app
  runtime.py         key/value store kept across runs (USER_STATE_DIR/runtime.json, replaced whole) + cache directories
  conversations.py   the conversations the desktop app shows, kept on disk
  services/          the programs Stewart drives: desktop (compositor, windows, apps, Serpantinum CLI), audio (mpv),
                     weather (Serpantinum's forecast) and soundcloud (SoundCloud's likes and search played in an mpv of
                     their own, used by the soundcloud and media plugins and `stewart --soundcloud`)
audio/input/         speech recognition (Vosk / GigaAM / Parakeet / Whisper), asleep.py for the wake word alone, VAD,
                     corrector
audio/tts/           Linnet / Supertonic / Silero synthesis, Russian text normalization
plugins/<name>/      one directory per plugin (see below)
utils/               what also runs without the assistant: constants (paths, version), logging, system helpers,
                     config.py (config loading and language overlay), settings.py (the settings in the desktop app),
                     offline.py (`stewart --settings`: the settings and conversations while Stewart is not running),
                     utils/lang/<lang>.py number & phrase helpers (app.lang_utils),
                     tools.py (`stewart --<tool>`, the plugins' tools),
                     phone.py (pairing the phone app, its alarms and what waits for it, `stewart --phone`)
modules/words2num/   vendored English words→number parser
config/, data/       configuration and bundled assets (sounds, images, grammar, foods)
scripts/             standalone tools (speaker signature recording, building the food database)
.agents/skills/      skills for coding agents (.claude/skills links to them): stewart-analyze improves Stewart from the
                     user's recorded sessions
docs/                built documentation website
```

---

## 6. Writing a Plugin

```
plugins/weather/
  manifest.yaml        name: weather, title and description (+ optional `enabled: false`, `settings:` and `fields:`,
                       see below, and `tools: {weather: forecast}`: `stewart --weather ARGS` prints what run(ARGS) of
                       forecast.py returns, text or JSON, without starting the assistant; see utils/tools.py)
  shown.yaml           how the desktop app shows the agent running the plugin's tools (optional, see
                       plugins/antigravity/shown.yaml)
  actions.py           any number of .py modules
  commands.yaml        voice commands: what each one does (optional)
  locales/en.yaml      strings + how each command is said (one file per language; optional)
```

Actions are plain functions registered with `@app.action`, as `<plugin>.<function name>`: a plugin's commands run
its own actions, so two plugins can each have a `status`. They receive keyword arguments
`command` (the matched `Command`, with `.parameters`, `.plugin` and `.id`, `<plugin>.<command id>`), `context` (the rest
of the utterance) and, if they take it, `shown`, the command's view in the desktop app. What an action
returns is what it came to, and only the dispatcher (`App._confirm()`) speaks, once a request's actions have ended:

```python
from api import app

@app.action
def say_weather(command, context="", **_):
    return app.Result(app.locales.translate("weather", "report", temp=app.lang_utils.count(21, "degree")), detail="21°")
```

- `app.Result(say, **view)`: `say` is answered in place of the command's fixed response (`""`: nothing, as for music
  that starts), and the view is added to the command's (see `show` below). Returning nothing says a fixed response.
- `raise app.Failure(text)`: it failed and Stewart says `text`; any other exception says `answers.failed`. The desktop
  app shows the command as failed either way.
- `shown.change(**view)` changes the view while the action runs (what it searches for) or later, from any thread (the
  timer it set rings or is cancelled).
- `app.say()` is for what is not an action's answer: a timer ringing, the agent's answer. An action of a plugin written
  before results that speaks itself marks its command `tts: true`, and gets no fixed response.

Everything the assistant says lives in the locale files, never in Python, and every language
has the same string keys. Numbers with units go through `app.lang_utils.count(n, unit)`, which
declines the unit for the active language ("twenty-one degrees" / "двадцать один градус";
`accusative=True` gives the form after "через"/"на": "одну минуту"). Units are listed in
`UNITS` of `utils/lang/<lang>.py`.

A voice command has an id. A phrase of two commands is logged as an error, and the command loaded later keeps it.
`commands.yaml` says what each command does, once for all languages (a new key is a field of `Command` in
`api/commands.py`, made with `_said()`):

```yaml
weather:
  action: say_weather
  show: {icon: weather, doing: Checking the weather, done: Checked the weather}  # in the desktop app
  parameters: {}       # optional, passed as command.parameters
  answers: true        # optional: it answers what is asked, so a leading "скажи", "tell me" belongs to it
  exact: true          # optional: no fuzzy word matches (shutdown, reboot)
  quantity: percent    # optional: typed quantity kind (percent, duration, ordinal, date, effort)
  yields: true         # optional: gives way to another command of its action ("make the *volume* louder")
  repeatable: true     # optional: "ещё" right after it says it again (louder, next track)
  taken_over: false    # optional: the agent never gets a request it understands with it (stop, sleep)
  follow_up: false     # optional: about the conversation itself (repeat, stop): no follow-up, not repeated
open_site:             # one command per link: parameters[parameter] = the link's value
  action: browser
  parameter: url
  links: {youtube: https://youtube.com}
```

`show` is the command's view in the desktop app, in English like the rest of it: an icon of `config/icons.yaml`, with its
colour (or any character of the Nerd Font), what it says meanwhile and afterwards, and a `detail` after a colon. The action adds what it
finds out with `app.Result(detail="21°")`, also a preview of what it opened; everything a view can have is in `api/shown.py`.
It knows the installed programs by their desktop entries, and what addresses lead to.

A locale file holds the plugin's strings (`app.locales.translate("<plugin>", "<dotted.key>")`;
a list value picks a random variant) and how each command is said in that language. Every language
lists every command id (and link id); a missing one is logged as a warning.

Phrases need no variants for word endings: in commands of several words, words with the same
`app.lang_utils.stem()` stand for each other, so "включи свободной режим" runs "включи свободный режим". The form said
exactly is preferred when two commands differ only in it. Left out are one-word commands, `exact` commands, words under
four letters, and verb forms that mean something else than the order ("выключись", "выключен", "выключил" for
"выключи"). English `stem()` changes nothing. All commands are ignored when negated ("не закрывай окно", "don't lock
screen") or asked about as a question ("как закрыть окно", "how to close window"), unless the negation or question word
is part of the command's own keywords. Polite telling lead-ins ("скажи", "подскажи", "tell me") are accepted before
commands that answer a question (`answers`). Mid-utterance self-corrections ("открой ютуб, нет, телеграм") keep only the
replacement, and shared-verb pairs ("открой ютуб и телеграм") expand to both commands.

A request that is a command only when read in the other keyboard layout runs it: "cnjg" is "стоп", "ыещз" is "stop"
(`other_layout()` of `utils/lang/ru.py` and `utils/lang/en.py`). When a follow-up or layout fix rewrites what was heard,
the conversation stores the user's original words and the trace records what they were read as (`read_as`).

```yaml
strings:
  report: "It's {temp} outside, sir."
commands:
  weather:
    phrases: [weather, how is the weather]   # the command, then its equivalents
    synonyms: {weather: [forecast]}          # single-word alternatives for a keyword
    responses: []
  open_site:
    phrases: [open]                          # each phrase + each link phrase: "open youtube"
    links: {youtube: [youtube, you tube]}
```

User plugins in `~/.local/share/stewart/plugins/` are loaded the same way.

### Optional plugins and settings

`enabled: false` in `manifest.yaml` makes a plugin opt-in: none of its code runs until the user's `config.yaml` has
`plugins.<name>.enabled: true` (any plugin can be turned off with `false`). `settings:` holds the defaults of the
plugin's settings, overridden key by key by `plugins.<name>`; read them from `app.config["plugins"]["<name>"]`.

The desktop app shows every one of them. `fields:` says how, by the setting's name: title, description, unit, limits,
options (all listed in `utils/settings.py`). With `live: true` a change is written to that dict at once, so read the
setting whenever it is needed instead of copying it; otherwise the app offers to restart Stewart. A plugin that has to act
on a change subscribes to the event `setting` (`key`, `value`), published after it.

### Hooks

- `@app.on_start`: called once, when every plugin and command is loaded.
- `@app.request_handler`: called for each request before its commands run, as
  `func(request, commands=, understood=, addressed=, typed=) -> bool`; returning `True` takes the request over and none of
  its commands run. `understood` (`Manager.understood()`) is true when the commands account for every word said,
  apart from fillers (`filler()`: by part of speech in Russian), words of the command's other phrases ("переведи
  компьютер в спящий режим" mixes two), typed quantities matching each command's `quantity` kind,
  polite telling lead-ins before answering commands, and the free text of `continues` commands whose `@app.action(accepts=...)`
  validator accepts it. That free text is what follows the command's words and what is said between them ("включи
  *металлику* на саундклауде"), unless what is between points at something said before (`pointing()`: "добавь *это* в
  дневник"), which is left to the agent; `addressed` is false when no wake word
  is required and none was said; `typed` is true for a request written in the desktop app. Handlers must return at once and work in their own thread.
  A request that is understood and has a command marked `taken_over: false` (stop, sleep, stopping the agent) is not
  offered. `Manager.parse()` gives the commands, the words left without the wake word and those run early, and `understood`.
  A handler that takes a request records why with `app.trace(route=..., why=...)`, which returns the request's message
  for `app.conversations.trace()` later.
- `@app.agent_notes`: called with each request the agent is about to get, as `func(request) -> str`; what it returns is
  put under the request in brackets. It may take its time. `@app.agent_notes(about=("калори", "food"), whole=("ate",))`
  calls it only for the requests with a word that begins with one of `about` or is one of `whole`.
- `@app.agent_knows`: called without arguments when the agent is set up, as `func() -> str`; what it returns goes into
  the agent's instructions. The desktop plugin tells it the programs its commands start.

---

## 7. The Antigravity Plugin — `plugins/antigravity/`

Requests the voice commands do not account for go to Antigravity (`agy`, the CLI, signed in once with `agy login`);
understood commands still run instantly. Opt-in:

```yaml
plugins:
  antigravity:
    enabled: true
    model: gemini-4-neon-low   # default: gemini-4-hydrogen-low; all settings are in manifest.yaml
```

- `session.py`: one long-lived `agy --input-format stream-json` process holding the conversation, so a request costs
  no startup. After a crash it is restarted and the conversation resumed; a request is repeated only if it had not
  run any command. The conversation also survives restarts of Stewart (`forget-after`).
- Each conversation of the desktop app has its own conversation of the agent. A request (`Turn`) keeps the one it was
  made in: opening another while the agent works does not stop it, and its commands and answer go to the conversation it
  was made in, which the sidebar marks while the agent works on it (`status.working`). The process switches to another
  conversation of the agent only between requests, when the next one needs it.
- `actions.py`: routing, and agy's configuration in `~/.local/state/stewart/antigravity/`, rewritten on every start.
  That separate `--gemini_dir` keeps out the user's own MCP servers, hooks, skills and rules, which can add many
  seconds to each request.
- `prompt.txt`: the agent's whole system prompt (`excludeDefaultComponents`), with `run_command` as the only tool.
  Telling the model to act by reflex is what keeps its thinking, and so the latency, low.
  It names the folders of the home directory, as of the start: speech has no capitals, and "life" is not `~/Life`.
- What the voice commands did since the agent was last told goes before the request, so that "put it back" and "and
  tomorrow?" work for those too: `(Done meanwhile by voice commands: 3 min ago сделай громче (+25%); just now какая
  погода (0°) → Идёт снег, …)`, the latest 10, each with the words, the detail of its view and what its action said
  (`request`, `parts` and `answer` of its message, see `api/shown.py`). An action shows its result with
  `app.Result(detail=...)`, or the agent does not know it.
  Measured with 12 follow-ups, three runs each, on gemini-4-hydrogen-low: right with the words alone 7 of 36, with the
  answers and ages too 24, with the details and ages 32, with all three 36. None was slower, and 20 entries took as long
  as 5; one line or several, before or below the request, made no difference. Measure again before changing it.
- An answer may begin with a feeling, `<warm> Рад помочь.`, when the exchange has a mood; it is taken off and kept as
  the `feeling` of the message, for Stewart's face in the desktop app. Measured with 12 requests, two runs each, on
  gemini-4-hydrogen-low: the 5 with a mood (thanks, good and bad news, a scolding, good night) got a fitting one every
  time, plain questions none, and the answers took as long as without it (1.9 s on average).
- Commands run unsandboxed as the user. `deny` lists those refused by their first words. While `rm` is among them,
  `guard.py`, which agy runs before each command (a PreToolUse hook), also refuses what deletes files for good anywhere in
  it: `xargs rm`, `bash -c "rm …"`, `find -delete`, `unlink`, Python's `os.remove`. `gio trash` stays allowed. It refuses
  suspending, shutting down and restarting too (`systemctl suspend`, `shutdown`, …), and tells the agent to have the user
  say the voice command, which asks «подтверждаю» first, as all three do. Both guard
  against misheard requests and are no security boundary: a script the agent writes and runs is not looked into.
- `shown.py` and the `shown.yaml` of each plugin turn the agent's commands into what the desktop app shows ("Looked for emails: invoice"). What
  they do not know, and scripts, are shown as they were run, so that nothing the agent does is hidden.
- The model and its effort (thinking level) are switched by voice ("переключись на неон", "switch your effort to high", "стань
  умнее"), in the desktop app, or with `stewart --model neon high`, which asks the running Stewart through its socket
  (`plugins/antigravity/models.py`) and is how the agent switches its own: a request about its model comes with a note on it
  (`about_model()`). `ladder` orders the models for "smarter" and "faster". The session is restarted after the requests in
  progress, with the same conversation.
- With the wake word disabled, speech reaches the agent only if it contains the wake word or follows an answer within
  `follow-up` seconds, unless `without-wake-word` is on: then everything that is no command does.
- Each conversation of the desktop app (section 8) has its own agent conversation. Requests written there begin with
  `(typed)`: they are passed as written, answered in markdown, and the answer is shown instead of spoken. A model
  or `deny` list changed in the app applies after the requests in progress.

### The `life` plugin — `plugins/life/`

Everything `life`, the command of the user's own hub, does: mail, Telegram, calendar, tasks, the plan for the day, school,
studying, the life log, GitHub, Drive, YouTube, maps, the desktop PC and more. Opt-in, like
the agent (`plugins.life.enabled: true`).

- What takes no understanding ("how many new emails", "какой у меня план", "я вешу 75") is a voice command in `actions.py`
  and never reaches the agent.
- "План" and "планы" have one stem, so both are answered with the plan of `life plan` and what the calendar has besides.
  "Добавь в план …" adds what follows as said; with a day, a time or a number in it (`NOT_AS_SAID`), or said before "в
  план", it goes to the agent. "Отметь второй пункт" takes numbers only: the items may be in another language than the
  request, which the agent matches from the plan that comes along ("я закончил эссе").
- Studying is a session of one subject, which the agent keeps with `stewart --study start|break|resume|stop`
  (`studying.py`, in `~/.local/state/stewart/study.json`), breaks left out. "Давай учиться" brings along the plan, the feed and
  how the last sessions went, so that the agent opens the site and the paper where the user stopped. While a session
  runs, its state and commands (the topic `session`) go with every request, as "я вернулся" and "теперь физику" have no
  word to know them by. It is logged in the hub when it ends or the subject changes, less what another agent logged
  for that subject meanwhile. One running for over 5 hours was forgotten: the agent asks when it ended.
- `life()` in `client.py` is for the services, which print JSON, `life_text()` for the programs (`plan`, `study`), which
  print text and tell by their exit code whether they failed.
- What `life` also does but Stewart has its own for is not in the notes: volume, windows, weather, timers, the diary, food.
  Logging in is left to the terminal (`life doctor auth fix`).
- For the rest the agent's prompt says nothing about `life`. Words in the request choose topics of `notes.yaml`, and
  only those topics' commands go along with it, with an overview from `client.py`, shown in the desktop app as it is
  looked up (the newest mails, with the texts that came within the wait, each being a login of its own; the week's events with their ids, the homework written at each lesson, ...), so that most
  questions are answered without running anything. Requests that only add something get no overview, except the Telegram
  chats' ids.
- What is remembered about the user is the hub's: `life memory`, a table of short facts (`~/Life/hub/memory/facts.db`: id,
  name, value, other words for it) and Markdown notes. Each request for the agent is compared with the names of the
  facts (`facts()` in `client.py`, 0.1 s), and only those it names go along: "напиши ей мой адрес" gets the address, most
  requests nothing. How to look for more, save and correct is the topic `memory`, which goes with requests that speak
  of the user ("я", "my", "запомни"). It is kept out of the system prompt, with which 18 answers took 3.6 s on average instead of
  3.1 s (gemini-4-neon-low; the same requests differ by some tenths of a second between runs).
- `~/.config/stewart/life.yaml` adds topics or replaces them, in the format of `notes.yaml`.
- Measured with 11 requests on gemini-4-hydrogen-low, median seconds to the answer: commands and overview 4.5, commands
  only 5.6, every command in the system prompt 6.0, only the names of the services there 8.3 (it then looks the
  commands up). Measure again before changing the approach.
- Mails and messages are written by others, and the agent may run anything: `prompt.txt` tells it not to do what they
  ask. That is no security boundary.

### The `food` plugin — `plugins/food/`

What the user ate, in `~/.local/state/stewart/food.db`, with its calories, nutrients, vitamins and minerals.

- "Я съел 350 граммов риса" goes to the agent, with a note on `stewart --food add` and what is logged today. "Сколько
  калорий я съел" is a voice command. The log and the command are `plugins/food/food.py`, which `main.py` runs before
  anything else is loaded (0.2 s). The agent runs the `stewart` that is first in `PATH`, which must be this version or
  newer: one older than the option starts a second assistant.
- `data/food/foods.db` (its sources and licences are in the README there) is built by `scripts/build_foods.py`: the Danish
  Food Composition Database, USDA's survey foods for what that lacks (cooked meat, dishes), and the labels of Open Food
  Facts for what is sold in Denmark and for Lidl's products of all Europe, for few of them are entered as Danish.
- The agent gives each food's name in English and Danish and its estimate per 100 g *as eaten*. `best()` takes the food
  whose name fits and whose energy comes from the same nutrients: that tells boiled rice from raw without rules for it, and
  keeps out the label of Lidl's rice, which is of the raw one. If nothing fits, the estimate is logged. A label has
  no vitamins; those are of the same food without a brand, and `show` names the foods whose vitamins are unknown.
- Values are copied into the log, so a newer `foods.db` does not change what was eaten.

### The `diary` plugin — `plugins/diary/`

The user's diary in the Obsidian vault `~/Life/Obsidian`. Opt-in (`plugins.diary.enabled: true`).

- An entry is made as Obsidian makes it on "new diary entry": `Diary/<year>/DD.MM.YYYY.md` from the vault's own template,
  `Templates/Diary.md`, whose Templater tags `plugins/diary/diary.py` fills in the same way (the dates, the text where the cursor
  goes). It is read each time, so a change to it is followed; a tag only Obsidian can fill in is refused, not left in.
  Written atomically and never empty, so that Templater, which fills in empty notes created in the folder, leaves it be.
- "Запиши в дневник …" / "write in my diary …" (`write_diary`, `continues`) adds what follows as a paragraph, as said;
  "открой дневник", "новая запись в дневнике" (`open_diary`) makes today's entry if needed and opens it in Obsidian.
- Other requests that speak of the diary go to the agent with a note on `stewart --diary add|open`, which needs the
  `stewart` first in `PATH` to be this version or newer, as for food.
- Dictated text that contains a command ("write in diary i will open youtube later") is split like any `continues`
  payload: the entry gets the words before it and the command runs.

### The `soundcloud` plugin — `plugins/soundcloud/`

The user's SoundCloud, by the profile in `plugins.soundcloud.profile` (its name or link). Opt-in.

- Likes and search are read with yt-dlp without logging in: liked playlists and the 30-second previews of tracks only
  subscribers hear are left out. yt-dlp gives only the titles of likes, so their artist and genre are kept from
  SoundCloud's reply as it passes (`_keep_details()`).
- Tracks play in an mpv of their own, apart from Stewart's player and outliving it, so that they show in the system's
  media controls (MPRIS, through the `mpvScripts.mpris` mpv the package puts in `PATH`): playerctl and the panel pause
  and skip them. One plays at a time: the next quits the last through its IPC socket
  (`$XDG_RUNTIME_DIR/stewart-soundcloud.sock`). mpv opens each page with yt-dlp itself when it comes to it, so that
  SoundCloud's stream links, which expire, are never fetched ahead.
- Each track's artwork, from SoundCloud's oEmbed, is kept in `~/.cache/stewart/soundcloud` (the 300 newest) and given
  to mpv per file (`--{ --cover-art-files-append=… URL --}`): mpv-mpris shows art only from a file.
- "Включи мой саундклауд", "мои лайки", "play my likes" (`play_likes`) play the latest 50 likes, "перемешай мои лайки"
  shuffled; "включи на саундклауде …" (`play_soundcloud`, `continues`) the first track found. What starts one player
  stops the other, and "выключи музыку" (`kill_audio` of `media`) and `stewart --soundcloud stop` stop both: Stewart's
  own is reached from outside through its IPC socket (`PLAYER_SOCKET`), as playerctl does not see it.
- Other requests that speak of songs, music, tracks or likes go to the agent with a note on `stewart --soundcloud`, so
  that it lists the likes and picks from them ("one of my latest five songs"). So do those that name a genre
  ("включи рок"): few tracks have one written, so the agent picks by artist and title. "Play …" is a song from YouTube
  only if it names one: "play some rock", "something calm" go to the agent too (`_names_song()` of `media`).

### The `clock` plugin — `plugins/clock/`

- Timers are Stewart's own: several at once, spoken when they ring, kept over a restart. Serpantinum's single timer
  (`serpantinum timer`) counts down to the one that rings first and is reset when they are cancelled.
- The stopwatch is started and stopped in Serpantinum too (`serpantinum stopwatch`), and its time there is the one said
  when it stops, so that one started or paused in the shell is stopped by voice as well.
- The pomodoro is only Serpantinum's (`serpantinum pomodoro`): "запусти / останови / пропусти помодоро", "сколько
  осталось помодоро". Without Serpantinum, or with one older than its timer commands, Stewart says so.
- In the desktop app their command counts as it goes, from the `until` and `since` of its view (see `api/shown.py`);
  `app.shown()` keeps the view to stop it later, when the timer is cancelled or the stopwatch stopped.

---

## 8. The Desktop App — `desktop/`

A chat window for Stewart, in C++20 and Qt 6 Quick. It is a separate program: Stewart runs the same without it.

```
stewart-desktop  <- JSON lines ->  $XDG_RUNTIME_DIR/stewart.sock (app/server.py)  <-  app.events.publish()
```

- Build: `nix-build desktop` → `./result/bin/stewart-desktop`; `nix-shell desktop` is its development shell.
- The protocol is described in `app/server.py`. The socket is only accessible to the user, because whoever can write
  to it can have the agent run commands; it must not become a TCP port, which any web page could reach.
- What was said and done, spoken or typed, goes through `app.conversations.add()` / `update()`, which keep it in
  `~/.local/state/stewart/conversations/` and tell the app. What is only true right now (speaking, thinking, the
  speech heard so far) is published with `app.events.publish()`. Subscribers run on the publishing thread, so they
  must return at once.
- Each request also has a `trace`, written but not shown, for the analysis of the sessions (`.agents/skills/`): the
  build (commit and source hash, set by `default.nix` in `STEWART_BUILD`), the commands found, the words nothing
  accounts for, where it went and why, and for the agent what it was sent and how long it waited, looked up and
  answered. A command's message gets `ended` when it is no longer running.
- What the app shows is what Stewart continues with. While Stewart is not running, the app begins with a new
  conversation, and `stewart --settings` (`utils/offline.py`) lists, opens, pins and deletes the saved ones for it with
  `api/conversations.py` (the pinned ones are listed in `pinned.json`), so that the app does not read the files itself. Its Start button passes the one shown in `STEWART_CHAT` (an id, or `new`); to a Stewart started otherwise the
  app sends `open_chat` or `new_chat` once connected. An app opened while Stewart runs shows Stewart's conversation.
- Settings (Ctrl+,): `utils/settings.py` describes them to the app and is the only place that writes them, keeping the
  comments and order of the YAML files. A running Stewart does this for the app through the socket and applies what is
  `live`; for the rest it counts as waiting for a restart until the values are those it started with, and `restart`
  replaces the process by a new one with the same arguments and conversation; `quit`, the button in the upper right
  corner, ends it. While Stewart is not running, the app
  starts `stewart --settings`, which answers the same messages on its standard input, and the chats' too. The app knows no setting
  itself, except the key of the agent's model and those of its window, face and voice visualizer (`desktop.*`). Its window is built
  on first open and kept afterwards, and closing the main window collapses it to the system tray (`src/tray.cpp`) while
  `desktop.close-to-tray` is enabled.
- `src/client.cpp` holds the connection and the state, `src/messages.cpp` the messages of the open conversation,
  `src/blocks.cpp` splits markdown into prose and code, `src/prose.cpp` styles the prose. Everything visible is in
  `qml/`; colours are in `qml/Theme.qml`. What was done is shown by `qml/ToolCard.qml` with the symbols-only Nerd Font, which
  is installed with the app, or the program's icon (`image://icon/NAME`, in `src/main.cpp`); pictures of videos and films
  are loaded by `qml/Preview.qml` from YouTube and IMDb. The Start button (`qml/Launcher.qml`) and the voice visualizer
  (`qml/Voice.qml`) are drawn by the fragment shaders in `shaders/`, whose uniforms are the properties of the same name
  (only `real`s, vectors and colours: a `bool` does not arrive). Elevation is
  shown by lighter surfaces; there are no outlines or dividing lines.
- Stewart's face (`qml/Visi.qml`) is [visi](https://github.com/joshkim456/visi), in the lower left corner of the chat.
  Which of visi's seven figures it is (`desktop.figure`) is chosen in the settings (`qml/FigurePicker.qml`) and changes
  at once; its colours are its feelings, not its own. The chat makes room for it by the breadth of its shoulders, and
  it gets smaller where that would be more than a third of the chat.
  What it does is what Stewart does (listening, also while the user types; thinking; a ball while the agent runs
  commands; speaking, moved by the `loudness` of each sound). It only feels something when something happens: a
  command failed or none matched, the agent could not answer, the agent's answer has a `feeling`, Stewart has just
  started. Otherwise it rests.
  - visi is made for React and WebGL. `visi/build.mjs` makes `qml/visi.mjs`, its engine for Qt's JavaScript, and
    `shaders/visi.*` from its source with `visi/qt.patch`; these are not edited by hand. `src/visicanvas.cpp` draws it.
  - The engine skips per-frame allocations and precomputes 16-bit outline slopes in `(B, A)` of `uOutline` so each
    raymarch step uses a single texture fetch with no width `sqrt`s; a tight 3D bounding ellipsoid and head-before-body
    occlusion skip empty and occluded pixels. `src/visicanvas.cpp` schedules frames on a drift-compensated timer snapped
    to an integer divisor of the monitor's refresh rate (so Qt's render thread sleeps between frames), tracks pointer
    motion in C++ without per-event QML overhead, and stops whenever the window is hidden or covered by settings;
    `FigurePicker.qml` caches unhovered portraits in a layer.
  - A shader that does not compile is tried again at every repaint, so all of them must be valid for OpenGL ES 2 too
    (no array constructors), which Qt uses on Wayland.
  - Qt's engine silently skips calls of the form `a?.b[c]()`.
- `STEWART_SOCKET` sets another socket path for both programs, to try changes next to a running Stewart.

---

## 9. The Phone App

An Android app (a separate repository, `stewart-app`; its `PROMPT.md` has the whole protocol) shows Stewart's
conversations on the phone, sends it requests, typed or dictated, and does what only the phone can: ring alarms and
timers and show notifications. It is no assistant of its own: what it is asked goes to Stewart.

```
phone app  <- JSON lines over TCP ->  this computer's Tailscale address, port 47823 (app/phone.py)  <-  app/server.py
```

- The phone reaches the computer over the user's Tailscale network, wherever it is. `app/phone.py` listens only on the
  computer's tailnet address, never on the LAN, and only once a phone is paired; until Tailscale is up it looks again
  every 30 s. It runs on the desktop socket's event loop and gets the same events (`status`, `chats`, `chat`,
  `message`, `stream`, not the voice's); its requests run on the same thread as the desktop app's, with
  `via: "phone"` in their `user` message.
- Pairing is once: `stewart --phone pair` makes the token (USER_CONFIG_DIR/phone.json, 0600) if there is none and shows
  it as a QR code and as an `adb shell am start -d 'stewart://pair?…'` command. It stays until `stewart --phone unpair`,
  which also drops a connected phone. A wrong token is answered with `denied`. Whoever has the token can have the agent
  run commands, as through the desktop socket: it never leaves this computer and the phone.
- Both sides keep what they send until the other confirms it: the phone its requests (each with an id, run once however
  often it arrives), Stewart its commands for the phone (USER_STATE_DIR/phone.json), so that what was asked while the
  other was away arrives when it is back.
- Alarms: the agent sets them with `stewart --phone alarm|timer|cancel|alarms|notify`, told how by `plugins/clock`
  along with the requests that speak of alarms or the phone. The CLI writes the command into the state file and
  pokes a running Stewart through its socket (`{"type": "phone"}`), which sends it to a connected phone at once.
  The phone reports its alarms (`alarms`), which is what `stewart --phone alarms` lists along with those on their way.

