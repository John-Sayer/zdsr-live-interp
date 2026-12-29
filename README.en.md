# ZDSR Live Interpreter (zdsr-live-interp)

[简体中文](README.md) | English | [Lessons Learned](docs/lessons-learned.md) | [Changelog](CHANGELOG.md)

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

Requires 64-bit Windows 10 2004+ and .NET Framework 4.x (built into Windows).

### One-click setup (recommended)

1. Download the latest English ZIP (`*-win-en.zip`) from [Releases](https://github.com/John-Sayer/zdsr-live-interp/releases) and extract it (or download the source ZIP via `Code` -> `Download ZIP`).
2. Double-click `01_setup.cmd` (`setup.cmd` in the source ZIP). If Windows SmartScreen shows "Windows protected your PC", select **More info** -> **Run anyway**.
3. The script fetches a self-contained portable Python 3.12 into `vendor/python/` (without modifying system `PATH`), detects GPU VRAM to choose the right profile (`gpu`, `gpu-lite`, or `cpu`), installs dependencies and native binaries, builds `proccap.exe`, and writes `config.toml`.
4. In the final step, review the third-party model licenses and enter `y` to download the weights (~4 GB for standard GPU, ~2.3 GB for lite/CPU).
5. Double-click the **争渡实时同传** desktop shortcut created during setup, or double-click `start.cmd` to launch (starts with `--gui` by default).

### Manual setup

See [docs/install.md](docs/install.md) for manual installation steps and full configuration reference.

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

- [Install](docs/install.md) | [Usage](docs/usage.md) | [Lessons Learned](docs/lessons-learned.md) | [Benchmarks](docs/benchmarks.md) | [Troubleshooting](docs/troubleshooting.md) | [Changelog](CHANGELOG.md)
- Licensed under Apache License 2.0. Model weights are excluded; see [NOTICE](NOTICE) for third-party licenses.
