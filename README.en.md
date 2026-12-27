# ZDSR Live Interpreter (zdsr-live-interp)

[简体中文](README.md) | English | [Changelog](CHANGELOG.md)

Local real-time speech interpreter for Windows. It captures system audio per process without virtual audio cables, runs local VAD, multilingual ASR, and Chinese translation, then outputs through ZDSR's dedicated speech channel or an always-on-top subtitle window. Runs fully offline and skips screen-reader processes by default to avoid feedback loops.

Without ZDSR, run `--speak none --gui` as a local live subtitle tool.

## Version & Hardware Guide

| Hardware | Recommended setup | Footprint & latency |
|---|---|---|
| Discrete GPU (6 GB+ VRAM) | Current **v0.2.0** defaults (`transcribe.cpp` + `Qwen3-ASR-1.7B-Q8_0` + `Hy-MT3-1.8B-Q8_0`) | ~4.6 GB VRAM, ~0.35 s median latency, 3-sentence context |
| Discrete GPU (~4 GB VRAM) | Stay on **v0.2.0**, download `--set legacy`, start with `--asr sensevoice` | ~2.5 GB VRAM, ~0.2 s latency |
| No discrete GPU (CPU-only) | Stay on **v0.2.0** with `--asr sensevoice --device cpu`, or use [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) | ~2.5–3.5 GB RAM, ~1.5–4 s latency (slower speech only) |

v0.2.0 defaults are too slow for real-time CPU-only use (>5 s). For the original 0.1 code and docs, open [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) or run `git checkout v0.1.0`.

## Highlights

- **Per-process audio capture**: Uses Windows Process Loopback; capture a single process (`--app`) or exclude by prefix (`ZDSR` by default).
- **Multilingual ASR guardrails**: fsmn-vad with incomplete-tail soft merge, low-energy noise filtering, and language hysteresis to prevent short foreign utterances from being misclassified as Chinese and skipped.
- **Context translation & clean exit**: Runs `Hy-MT3-1.8B` via `llama-server` over HTTP Keep-Alive with 3-sentence context and anti-leakage prompts; binds child processes to a Windows Job Object so closing the window releases VRAM immediately.

## Quick start

Requires 64-bit Windows 10 2004+, Python 3.11+, .NET Framework 4.x, `llama-server.exe`, and `transcribe.cpp` for the default backend (see [docs/install.md](docs/install.md)).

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

## Common commands

| Command | Purpose |
|---|---|
| `python live_interp.py --gui` | Screen-reader speech + subtitle window |
| `python live_interp.py --app chrome` | Capture a single process |
| `python live_interp.py --lang Japanese` | Fix source language |
| `python live_interp.py --asr sensevoice` | Use lightweight ASR backend |
| `python live_interp.py --speak none --gui` | Subtitles only |

See [docs/usage.md](docs/usage.md) or run `python live_interp.py --help` for all options.

## Documentation & License

- [Install](docs/install.md) | [Usage](docs/usage.md) | [Benchmarks](docs/benchmarks.md) | [Troubleshooting](docs/troubleshooting.md) | [Changelog](CHANGELOG.md)
- Licensed under Apache License 2.0. Model weights are excluded; see [NOTICE](NOTICE) for third-party licenses.
