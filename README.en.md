# ZDSR Live Interpreter (zdsr-live-interp)

[简体中文](README.md) | English | [Version History & v0.1.0](CHANGELOG.md)

Translate whatever audio your computer is playing into Chinese in real time, and hear it through a screen reader's dedicated channel or read it in an always-on-top subtitle window. Audio capture, speech recognition, and translation all run locally without network calls.

You do not need ZDSR: `--speak none --gui` turns it into a local real-time subtitle tool.

## Version & Hardware Guide

Choose a configuration based on your hardware:

| Hardware | Recommended version & mode | Expected footprint & latency |
|---|---|---|
| **Discrete GPU with 6 GB+ VRAM** (recommended) | Current **v0.2.0** defaults (`Qwen3-ASR-1.7B-Q8_0` + `Hy-MT3-1.8B-Q8_0`) | ~4.6 GB VRAM, ~0.35 s median latency, high multilingual accuracy with 3-sentence context |
| **Discrete GPU with ~4 GB VRAM** | Stay on **v0.2.0**, run `download_models.py --set legacy`, start with `--asr sensevoice` | ~2.5 GB VRAM, ~0.2 s latency; keeps v0.2.0 process cleanup and guardrails |
| **No discrete GPU (CPU-only)** | Stay on **v0.2.0** with `--asr sensevoice --device cpu`, or switch to [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) | ~2.5–3.5 GB RAM, ~1.5–4 s latency; usable only for slower speech |

- **v0.2.0 defaults are not practical for real-time CPU-only use**: running `Qwen3-ASR-1.7B` and `Hy-MT3-1.8B` on CPU typically exceeds 5–10 s per utterance.
- **To browse or use the original 0.1 release**: open the [v0.1.0 tree](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) or run `git checkout v0.1.0`. See [CHANGELOG.md](CHANGELOG.md) for the full version history.

## Features

- Per-process capture with Windows Process Loopback. No virtual audio cable, and you still hear the original audio.
- Skips processes whose names start with `ZDSR` by default, so the spoken translation is not captured again.
- Local multilingual ASR with guardrails: fsmn-vad segmentation with incomplete-tail soft merge, low-energy noise filtering, `transcribe.cpp` (`Qwen3-ASR-1.7B` GGUF) as the default engine with multilingual language hysteresis, plus PyTorch Qwen3-ASR and SenseVoiceSmall backends.
- Context-aware local translation: `llama-server` with `Hy-MT3-1.8B` over HTTP Keep-Alive, carrying the previous 3 sentences by default with delimited prompts to avoid context leakage.
- Clean VRAM release: binds child processes (`proccap.exe` and `llama-server.exe`) to a Windows Job Object (`KILL_ON_JOB_CLOSE`) so closing the window terminates them immediately.
- Two outputs: ZDSR's dedicated channel, or an always-on-top subtitle window with source text and translation.

## Requirements

- 64-bit Windows 10 2004 or newer
- Python 3.11 or newer
- .NET Framework 4.x (the bundled `csc.exe`)
- Discrete GPU with 6 GB+ VRAM (Vulkan or CUDA) recommended; for smaller VRAM or CPU-only setups, use `--asr sensevoice` or [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0)
- `transcribe.cpp` Python bindings and native library for the default backend (or use `--asr sensevoice` / `--asr qwen`)
- llama.cpp's `llama-server.exe` and a GGUF translation model
- FFmpeg (only for `--file` replay)

## Quick start

```bash
git clone https://github.com/John-Sayer/zdsr-live-interp.git
cd zdsr-live-interp
python -m venv .venv
.venv\Scripts\activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt

python tools/download_models.py
copy config.example.toml config.toml
python live_interp.py --gui
```

The first run compiles `native/proccap.exe` automatically. Before running, check `paths.transcribe_lib`, `paths.asr_gguf`, `paths.llama_server`, `paths.gguf`, and `speak.zdsr_api` in `config.toml`.

See [docs/install.md](docs/install.md) (in Chinese) for detailed installation and configuration, and [CHANGELOG.md](CHANGELOG.md) for version history.

## Common commands

| Command | Purpose |
|---|---|
| `python live_interp.py --gui` | Subtitle window + screen-reader speech |
| `python live_interp.py --app chrome` | Capture only the named program |
| `python live_interp.py --lang Japanese` | Fix the source language |
| `python live_interp.py --asr sensevoice` | Switch to the lightweight fast ASR backend (low VRAM / CPU) |
| `python live_interp.py --speak none --gui` | Subtitles only, no ZDSR |
| `python live_interp.py --file sample.mp4 --speed 1.0` | Replay a file at real speed and print latency |

See [docs/usage.md](docs/usage.md) (in Chinese) for all options, or run `python live_interp.py --help`.

## Measurements

- 30-second English synthetic speech replay: `transcribe.cpp` (Vulkan, `Qwen3-ASR-1.7B-Q8_0`) + `Hy-MT3-1.8B-Q8_0` uses about 4.6 GB VRAM total, starts in about 5 s, and reaches a median end-of-speech to translation latency of 0.35 s (max 1.01 s).
- 20 consecutive multilingual sentences with 3-sentence context over HTTP Keep-Alive: median 103 ms, max 195 ms, 0 context-leakage errors.

See [docs/benchmarks.md](docs/benchmarks.md) (in Chinese) for details.

## Notes

- Use `127.0.0.1`, not `localhost`, for the translation service. Windows tries IPv6 first and adds about 2 seconds per request.
- ZDSR's PID changes after a restart. Exclude by process name, not PID.
- Source text and translations are written to `runs/` by default; use `--no-record` to disable. `runs/` is git-ignored.

See [docs/troubleshooting.md](docs/troubleshooting.md) (in Chinese) for more issues and limitations.

## License

Apache License 2.0. Model weights are not distributed with this repository; see [NOTICE](NOTICE) for third-party components and model licenses.
