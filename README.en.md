# ZDSR Live Interpreter (zdsr-live-interp)

[简体中文](README.md) | English

Translate whatever your computer is playing (videos, games, meetings) into Chinese in real time, and hear it through a screen reader's dedicated channel or read it in an always-on-top subtitle window. Audio, recognition and translation all run locally; no network calls.

You do not need ZDSR: `--speak none --gui` turns it into a local real-time subtitle tool.

## Features

- Per-process capture with Windows Process Loopback. No virtual audio cable, and you still hear the original audio.
- Skips processes whose names start with `ZDSR` by default, so the translated speech is not captured again.
- Local segmentation, ASR and translation: fsmn-vad, SenseVoiceSmall or Qwen3-ASR, and HY-MT1.5.
- Two outputs: ZDSR's dedicated channel, or an always-on-top subtitle window with source text and translation.

## Requirements

- 64-bit Windows 10 2004 or newer
- Python 3.11 or newer
- .NET Framework 4.x (the bundled `csc.exe`)
- NVIDIA GPU recommended; CPU works but latency is much higher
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

The first run compiles `native/proccap.exe` automatically. Before running, check `paths.llama_server`, `paths.gguf` and `speak.zdsr_api` in `config.toml`.

See [docs/install.md](docs/install.md) (in Chinese) for detailed installation, model download and configuration.

## Common commands

| Command | Purpose |
|---|---|
| `python live_interp.py --gui` | Subtitle window + screen-reader speech |
| `python live_interp.py --app P5R` | Capture only the named program |
| `python live_interp.py --lang Japanese` | Fix the source language; more stable than auto-detect |
| `python live_interp.py --speak none --gui` | Subtitles only, no ZDSR |
| `python live_interp.py --file x.mp4 --speed 1.0` | Replay a file at real speed and print latency |

See [docs/usage.md](docs/usage.md) (in Chinese) for all options, or run `python live_interp.py --help`.

## Measurements

31 seconds of English, 13 sentences: with SenseVoiceSmall, end-of-speech to translation had a median of 0.18 s; with Qwen3-ASR-1.7B, 0.92 s. In the full chain, all 13 sentences were correct and no ZDSR speech was captured.

See [docs/benchmarks.md](docs/benchmarks.md) (in Chinese) for the data and the test method.

## Notes

- Use `127.0.0.1`, not `localhost`, for the translation service. Windows tries IPv6 first and adds about 2 seconds per request.
- ZDSR's PID changes after a restart. Exclude by process name, not PID.
- Source text and translations are written to `runs/` by default; use `--no-record` to disable. `runs/` is git-ignored.

See [docs/troubleshooting.md](docs/troubleshooting.md) (in Chinese) for more issues and limitations.

## License

Apache License 2.0. Model weights are not distributed with this repository; see [NOTICE](NOTICE) for third-party components and model licenses.
