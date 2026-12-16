# Possible English TTS models for Stewart

Context: Stewart currently uses Supertonic's original 66M English-only ONNX model (`audio/tts/synthesis.py`, `supertonic` 1.3.1) on CPU with no PyTorch dependency (`default.nix`), and streams audio chunk-by-chunk through `render()` (`audio/tts/synthesis.py`). Russian stays on Silero `v5_6_ru` via `voicesynth` ONNX.

Compiled 2026-12-16, focused on recent, fast, English-focused open-weight models suitable for local CPU / low-latency assistant use.

---

## Top recent English-focused candidates

### 1. Gradium Phonon (`gradium/phonon-13.3m-en` and `gradium/phonon-31m-en`)
- **Released:** `phonon-31m-en` in October 2026; micro-series (`13.3m`, `6.8m`, `4.5m`) on December 15, 2026.
- **Size / output:** `phonon-31m-en` is ~65 MB quantized (24 kHz mono); `phonon-13.3m-en` is ~22 MB total (~16M params including the 2.7M codec).
- **Speed / streaming:** True frame-level streaming on a single CPU core, 30–100 ms time-to-first-audio.
- **Quality & voices:** Built by former Kyutai researchers (flow-matching + Mimi-style codec). `phonon-13.3m-en` beat the October 31M model in Gradium's blind pairwise listening tests (Elo) and hard-sentence WER (~1.8% on numbers/dates). Built-in male/female voices and custom voice support; occasional stumbles on unusual acronyms or alphanumeric strings.
- **Runtime (no PyTorch):** Rust-backed Python package `ptts` (`gradium-ai/xn-ptts`) or pure `onnxruntime` (`rasa/phonon-31m-en-onnx`, `onnx-community/phonon-31m-en-ONNX`).
- **License:** `phonon-31m-en` is **Apache 2.0**. The December 15 micro-models (`13.3m`, `6.8m`, `4.5m`) and `40m-multilingual` are **CC BY-NC 4.0** (personal use only; unsuitable as commercial-friendly defaults in an AGPL repo).

### 2. VoxRT Linnet (`VoxRT/linnet-en-35m` / `VoxRT/LinnetTTS`)
- **Size / output:** ~41M parameters total (31.5M LM + 9.9M causal Vocos-style decoder), ~83 MB fp16 safetensors, 24 kHz mono, English-only.
- **Speed / streaming:** Fully causal, zero lookahead, emits 80 ms audio chunks. Published single-core desktop CPU numbers (i9-13900K): ~22 ms first-audio latency, ~0.11 RTF, ~187 MB peak RAM.
- **Voices:** Built-in male (`linnet-en-m1.npy`) and female (`linnet-en-f1.npy`) voices.
- **Runtime (no PyTorch):** Custom Rust runtime with NEON/AVX2 and Python bindings (`pip install linnet-tts`) — no PyTorch and no ONNX Runtime required.
- **License:** **Apache 2.0** for code, weights, tokenizer, and built-in voices.
- **Fit for Stewart:** Cleanest licensing and packaging match; chunks map directly into `render()`.

### 3. Soprano 1.1 (`ekwek1/soprano`, `Soprano-1.1-80M`)
- **Size / output:** 80M parameters, English-focused.
- **Speed / streaming:** Lossless streaming, ~15 ms latency on GPU (<1 GB VRAM) and faster than real-time on CPU.
- **Runtime (no PyTorch):** Supports ONNX, CPU (`pip install soprano-tts`), and `llama.cpp` GGUF (`prithivMLmods/Soprano-1.1-80M-GGUF`).
- **Extras:** `ekwek1/soprano-factory` supports fine-tuning a single dedicated voice if needed.
- **License:** **Apache 2.0**.

### 4. LuxTTS
- **Size / output:** Lightweight distilled ZipVoice-style model with native **48 kHz** output (matches Silero's sample rate) and voice cloning in a few steps.
- **Speed:** >150x real-time on GPU, faster than real-time on CPU.
- **Trade-off:** Heavier to package cleanly without PyTorch compared to Linnet or Phonon.

---

## Reference baselines (slightly older, still worth comparing)

### Kyutai Pocket TTS (`kyutai/pocket-tts` via ONNX)
- **Size / streaming:** ~100M parameters, streaming on CPU (~200–250 ms TTFA, faster in INT8 ONNX).
- **Voices:** 8 preset English voices plus 5-second zero-shot voice cloning.
- **Runtime (no PyTorch):** Community pure-ONNX ports (`thewh1teagle/pocket-tts-onnx`, `lookbe/pocket-tts-onnx-v2`) or C++ (`VolgaGerm/PocketTTS.cpp`).
- **License:** MIT code, **CC BY 4.0** weights.

### Kokoro-82M (`hexgrad/Kokoro-82M` via `kokoro-onnx`)
- **Size / output:** 82M parameters (~92 MB INT8 ONNX), strong English naturalness (MOS ~4.7) and text normalization (numbers, dates, abbreviations).
- **Fit for Stewart:** `espeak-ng` is already in `default.nix`, so `kokoro-onnx` is trivial to wire up; sentence-level synthesis rather than sub-sentence frame streaming.
- **License:** **Apache 2.0**.

---

## Suggested evaluation order

1. **VoxRT Linnet (`linnet-en-35m`)** — first pick for Apache 2.0 cleanliness, self-contained Rust Python wheel, and ~22 ms CPU streaming.
2. **Gradium Phonon (`phonon-31m-en` / `phonon-13.3m-en`)** — compare naturalness, voice variety, and latency against Linnet (use `31m-en` if Apache 2.0 is required).
3. **Soprano 1.1 (`Soprano-1.1-80M`)** or **Pocket TTS (ONNX)** — if neither Linnet nor Phonon sounds natural enough, or if custom voice cloning/fine-tuning is desired.
