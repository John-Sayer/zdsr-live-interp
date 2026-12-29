# 安装与配置

## 1. 一键安装（推荐）

系统要求：64 位 Windows 10 2004+、.NET Framework 4.x（系统自带 `csc.exe`）。

1. 下载仓库压缩包并解压，或使用 `git clone`。
2. 双击根目录的 `setup.cmd`（如遇 Windows SmartScreen 提示「Windows 已保护你的电脑」，选择「更多信息」->「仍要运行」）。
3. 脚本自动完成以下工作，不修改系统环境变量：
   - 下载独立便携版 Python 3.12 到 `vendor/python/`（含 `tkinter` 与 `venv`），创建 `.venv/`。
   - 按 NVIDIA 显存自动选择 `gpu`（6 GB+）、`gpu-lite`（4 GB 级）或 `cpu` 方案，测速选择最快镜像安装 PyTorch 与核心依赖。
   - 自动下载 `transcribe.cpp`（仅 `gpu` 方案）和 `llama-server.exe` 到 `vendor/`，生成 `config.toml` 并编译 `native/proccap.exe`。
   - 列出对应方案的模型权重与许可协议，输入 `y` 并回车后开始下载。
4. 安装完成后，直接双击桌面上的「争渡实时同传」快捷方式，或双击目录里的 `start.cmd` 启动（无参数时默认带 `--gui`）。

常用安装参数（命令行调用 `setup.cmd` 或 `scripts/setup.ps1` 时可用）：

- `-Profile gpu | gpu-lite | cpu`：强制指定硬件方案。
- `-UseSystemPython`：优先复用本机已有的 Python 3.11/3.12。
- `-SkipModels`：只装环境与二进制组件，跳过模型下载。
- `-NoShortcut`：不在桌面创建启动快捷方式。

## 2. 手动安装

### 依赖

- 64 位 Windows 10 2004+、Python 3.11 或 3.12、.NET Framework 4.x（自带 `csc.exe`）。
- `llama-server.exe`（从 [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) 下载）。
- 默认引擎需 `transcribe.cpp`（从 [transcribe.cpp Releases](https://github.com/handy-computer/transcribe.cpp/releases) 下载 `transcribe_cpp-*.whl` 及 Windows 原生包，如 `windows-x86_64-cpu-vulkan.tar.gz`）。使用 `--asr sensevoice` 可跳过此项。
- `ffmpeg`：仅 `--file` 回放需要。

### 安装 Python 包

```bash
git clone https://github.com/John-Sayer/zdsr-live-interp.git
cd zdsr-live-interp
python -m venv .venv
.venv\Scripts\activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
pip install transcribe-cpp
```

如需 `--asr qwen` 或实验功能 `--speak clone`，再按需安装可选依赖：

```bash
pip install -r requirements-optional.txt
```

### 下载模型

```bash
python tools/download_models.py               # 默认（6 GB+ 显存）：VAD + Qwen3-ASR-1.7B GGUF + Hy-MT3-1.8B GGUF
python tools/download_models.py --set legacy  # 轻量（4 GB 显存或纯 CPU）：SenseVoice + VAD + HY-MT1.5
python tools/download_models.py --set all     # 额外包含 PyTorch 版 Qwen3-ASR 与 Qwen3-TTS
```

## 3. 配置与启动

```bash
copy config.example.toml config.toml
python live_interp.py --gui
```

首次运行自动编译 `native/proccap.exe`（手动编译可运行 `powershell -NoProfile -ExecutionPolicy Bypass -File native/build.ps1`）。Windows 下可直接双击 `start.cmd`。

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
