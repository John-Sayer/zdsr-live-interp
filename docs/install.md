# 安装与配置

## 1. 依赖

- 64 位 Windows 10 2004+、Python 3.11+、.NET Framework 4.x（自带 `csc.exe`）。
- `llama-server.exe`（从 [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) 下载）。
- 默认引擎需 `transcribe.cpp`（从 [transcribe.cpp Releases](https://github.com/handy-computer/transcribe.cpp/releases) 下载 `transcribe_cpp-*.whl` 及 Windows 原生包，如 `windows-x86_64-cpu-vulkan.tar.gz`）。使用 `--asr sensevoice` 可跳过此项。
- `ffmpeg`：仅 `--file` 回放需要。

## 2. 安装 Python 包

```bash
git clone https://github.com/John-Sayer/zdsr-live-interp.git
cd zdsr-live-interp
python -m venv .venv
.venv\Scripts\activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
pip install path/to/transcribe_cpp-0.6.0-py3-none-any.whl
```

## 3. 下载模型

```bash
python tools/download_models.py               # 默认（6 GB+ 显存）：VAD + Qwen3-ASR-1.7B GGUF + Hy-MT3-1.8B GGUF
python tools/download_models.py --set legacy  # 轻量（4 GB 显存或纯 CPU）：SenseVoice + VAD + HY-MT1.5（需改 paths.gguf 并加 --asr sensevoice）
python tools/download_models.py --set all     # 额外包含 PyTorch 版 Qwen3-ASR 与 Qwen3-TTS
```

## 4. 配置与启动

```bash
copy config.example.toml config.toml
python live_interp.py --gui
```

首次运行自动编译 `native/proccap.exe`（手动编译可运行 `powershell -ExecutionPolicy Bypass -File native/build.ps1`）。Windows 下可直接双击 `start.cmd`。

### 核心配置项（`config.toml`）

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `paths.transcribe_lib` | 空 | `transcribe.dll` 路径（未装 native wheel 时填） |
| `paths.asr_gguf` | `models/Qwen3-ASR-1.7B-Q8_0.gguf` | `transcribe-cpp` 识别模型 |
| `paths.llama_server` | 空 | `llama-server.exe` 路径；留空则须填 `mt.url` |
| `paths.gguf` | `models/Hy-MT3-1.8B-Q8_0.gguf` | 翻译模型 |
| `paths.models_dir` | `models` | FunASR / PyTorch 模型目录；空则自动下载 |
| `asr.engine` | `transcribe-cpp` | `transcribe-cpp` / `qwen` / `sensevoice` |
| `asr.backend` | `vulkan` | `transcribe-cpp` 后端：`vulkan` / `cuda` / `auto` / `cpu` |
| `asr.device` | `cuda:0` | VAD 与 PyTorch 设备：`cuda:0` / `cpu` |
| `asr.silence_ms` | `600` | 断句静音阈值（毫秒） |
| `asr.smart_chunk` | `true` | 句尾未完结助词软等待合并 |
| `audio.exclude_prefix` | `ZDSR` | 跳过该前缀进程；空则不排除 |
| `mt.url` / `mt.port` | 空 / `8092` | 外部 OpenAI 兼容地址或本地端口 |
| `mt.context` / `mt.context_lines` | `true` / `3` | 上下文开关与参考句数 |
| `speak.mode` / `speak.channel` | `zdsr` / `1` | `zdsr` / `clone` / `none` 及争渡通道号 |

命令行参数优先级高于 `config.toml`。如需回退 0.1 原始版本，执行 `git checkout v0.1.0`。
