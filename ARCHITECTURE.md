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
  │   cached greeting (<2ms)    │               │   stt.wait_ready()          │
  └─────────────────────────────┘               └──────────────┬──────────────┘
                                                               │
                                                               ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                            App (app/app.py)                                 │
│                                                                             │
│  - Audio Stream: Reads 1024-sample mono PCM chunks (PyAudio @ 16kHz)        │
│  - Voice Activity Detection: Silero VAD, ONNX (audio/input/models/silero_vad.onnx)
│  - Pause Buffering: pause_threshold (0.8s) prevents mid-sentence cutoffs   │
│  - Wake-Word Detection: remove_trigger_word() handles 'стюарт', 'stewart'   │
│  - Command Matching: Manager.find() parses commands and synonyms            │
│  - Action Execution: Runs plugin actions (app.actions) in a thread pool    │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           AppAPI (api/app.py)                               │
│                                                                             │
│  - Config (api/config.py): config.yaml + user overrides + language file     │
│  - Plugins (api/plugins.py): loads plugins/*, their actions and commands    │
│  - Services: desktop (api/services/desktop.py), mpv audio (.../audio.py)    │
│  - Speech (api/speech.py) → audio/tts/:                                     │
│      • English (en)           -> Supertonic 66M, ONNX (audio/tts/synthesis.py)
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
- New Python dependency: add it to `pyproject.toml` `dependencies` and to `propagatedBuildInputs` in `default.nix`.
  New system tool: add it to `runtimeDeps` in `default.nix`.

- Tests: `python -m unittest` in `nix-shell` (they use temporary config and cache directories and run no system commands).

---

## 3. Speech Subsystems

### A. Speech-to-Text (STT) — `audio/input/recognition.py`
- **Supported Backends**: `whisper` (via `faster-whisper` CTranslate2) and `vosk` (Kaldi offline).
- **Recognition Strength Presets** (`audio.stt.strength` in `config.yaml`):
  - `low` / `fast`: `tiny` model, greedy decoding (`beam_size: 1`)
  - `medium`: `base` model, beam search (`beam_size: 2`)
  - `high` (default): `small` model, precision beam search (`beam_size: 5`)
  - `ultra`: `large-v3` model, precision beam search (`beam_size: 5`)
  *(Explicit `model` and `beam_size` keys in `config.yaml` take priority over presets).*
- **Pause & Cutoff Protection**:
  - `pause_threshold`: Number of seconds of silence required to end an utterance (default: `0.8s`). This allows natural pauses between words (300ms–600ms) without fragmenting sentences.
  - `vad_threshold`: Silero VAD threshold (default: `0.5`).
  - Pre-buffer: 350ms of audio preceding voice onset is preserved to avoid clipping initial consonants.
- **Model Readiness**: `STT.wait_ready()` ensures background model loading / downloading is complete before speech recognition starts.
- **Early Execution** (`app/early.py`, `settings.early-execution`, Vosk only): from Vosk's partial transcript, a command
  runs before the utterance ends once what follows it can only be another command (the next command is complete, or
  the next two words begin one). The last command and free-text (`continues`) commands wait for the end; a decision
  must be repeated by a newer partial transcript; speech is held (`Speech.hold/release`) until the user stops talking.
- **No PyTorch**: VAD and both TTS engines run on ONNX Runtime. The VAD session (`audio/input/vad.py`) uses one thread.

### B. Text-to-Speech (TTS) — `audio/tts/`
- **Dual Engine Architecture**:
  - `audio/tts/synthesis.py`: Core `TTS` class. English uses Supertonic's original English-only 66M model (`supertonic` package, voices `M1`–`M5`, `F1`–`F5`; downloaded to `~/.cache/supertonic/`). Auto-routes Russian speech to `SileroTTS`.
  - `audio/tts/silero.py`: `SileroTTS` engine using Silero `v5_6_ru` through `voicesynth`'s ONNX backend (48 kHz). Auto-downloads to `~/.cache/voicesynth/onnx/`.
- **Russian Speakers**: `aidar`, `baya`, `kseniya`, `xenia`, `eugene`. Default user voice is `eugene`.
- **Speaker Fallback**: If an invalid or foreign voice name is supplied, `SileroTTS` automatically falls back to a valid Russian speaker, preventing `ValueError` crashes.
- **TTS Caching**: Audio clips are hashed using `engine={engine}|{text}|prosody={prosody}|speaker={speaker}` and stored in `~/.cache/stewart/tts/` to eliminate engine collision.
- **Warm-up**: both engines synthesize a throwaway phrase right after loading, so the first answer does not pay
  the ~0.6–1 s first-synthesis cost.
- **Playback** (`audio/tts/playback.py`): one shared PortAudio instance (also the microphone's) plays sound within
  milliseconds; pw-play / paplay / aplay / mpv are the fallback. A spoken text of several sentences is synthesized
  sentence by sentence while the previous ones play (`join_sentences` keeps the engine's pauses between them).

---

## 4. Configuration & Localization

### Active Language Resolution
`utils/system.py:load_lang()` resolves language in the following priority order:
1. `STEWART_LANG` environment variable
2. CLI flag `--lang <code/name>` / `-l <code/name>`
3. `~/.config/stewart/lang.txt` (or `./config/lang.txt`)
4. `lang.prefix` in `~/.config/stewart/config.yaml` (or `./config/config.yaml`)
5. Fallback: `en`

### Language Normalization
`utils/system.py:normalize_lang()` standardizes aliases so `russian`, `ru`, `русский` all map to `ru`, and `english`, `eng` map to `en`.

### Configuration Files
- System defaults: `config/config.yaml` (plugin settings live under `plugins.<plugin name>`)
- User overrides: `~/.config/stewart/config.yaml` (or `$STEWART_CONFIG_DIR`), `~/.stewart/config.yaml`
- Language files: `config/langs/<lang>.yaml` — `specifications` (triggers, STT), `answers`, and the
  phrases of the built-in commands (`repeat`, `stop`, `sleep`, `grammar_restrict`; their data is in
  `config/commands.yaml`, see section 6)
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
main.py              CLI entry: arguments, startup sound/greeting, STT init, main loop
app/app.py           App: wake word, command matching, action dispatch, built-in actions
api/                 AppAPI (`from api import app`) and its services
  app.py             facade: lang, config, actions registry, say(), plugin loading
  commands.py        Command / Manager: fuzzy multi-command matching
  config.py          config loading and language overlay
  plugins.py         plugin loader
  speech.py          TTS with on-disk phrase cache
  locales.py         per-plugin translated strings
  events.py          session event history
  runtime.py         persistent key/value store + cache directories
  services/          desktop (compositor, windows, apps, Serpantinum CLI) and audio (mpv)
audio/input/         speech recognition (Vosk / Whisper), VAD, voice isolation, corrector
audio/tts/           Supertonic / Silero synthesis, Russian text normalization
plugins/<name>/      one directory per plugin (see below)
utils/               constants (paths, version), logging, system helpers, weather (Serpantinum),
                     utils/lang/<lang>.py number & phrase helpers (app.lang_utils)
modules/words2num/   vendored English words→number parser
config/, data/       configuration and bundled assets (sounds, images, grammar)
scripts/             standalone tools (speaker signature recording)
docs/                built documentation website
```

---

## 6. Writing a Plugin

```
plugins/weather/
  manifest.yaml        name: weather
  actions.py           any number of .py modules
  commands.yaml        voice commands: what each one does (optional)
  locales/en.yaml      strings + how each command is said (one file per language; optional)
```

Actions are plain functions registered with `@app.action`; they receive keyword arguments
`command` (the matched `Command`, with `.parameters`), `context` (the rest of the utterance)
and `history`:

```python
from api import app

@app.action
def say_weather(command, context="", **_):
    app.say(app.locales.translate("weather", "report", temp=app.lang_utils.count(21, "degree")))
```

Everything the assistant says lives in the locale files, never in Python, and every language
has the same string keys. Numbers with units go through `app.lang_utils.count(n, unit)`, which
declines the unit for the active language ("twenty-one degrees" / "двадцать один градус";
`accusative=True` gives the form after "через"/"на": "одну минуту"). Units are listed in
`UNITS` of `utils/lang/<lang>.py`.

A voice command has an id. `commands.yaml` says what each command does, once for all languages:

```yaml
weather:
  action: say_weather
  parameters: {}       # optional, passed as command.parameters
  tts: true            # the action speaks itself; otherwise a `responses` entry is said
  exact: true          # optional: no fuzzy word matches, ignored after "not" (shutdown, reboot)
open_site:             # one command per link: parameters[parameter] = the link's value
  action: browser
  parameter: url
  links: {youtube: https://youtube.com}
```

A locale file holds the plugin's strings (`app.locales.translate("<plugin>", "<dotted.key>")`;
a list value picks a random variant) and how each command is said in that language. Every language
lists every command id (and link id); a missing one is logged as a warning.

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
