# 安装与配置

## 1. 准备环境与硬件选型

- 64 位 Windows 10 2004 或更高版本（Process Loopback 需要）。
- Python 3.11 或更高版本。
- .NET Framework 4.x：系统自带 `csc.exe`，用于编译 `proccap.cs`。
- ffmpeg：仅 `--file` 回放时用到，已加入 PATH 就写 `ffmpeg`。
- `transcribe.cpp` Python 绑定与原生库（默认引擎所需；使用 `--asr sensevoice` 时可不装）。
- llama.cpp 的 `llama-server.exe` 和一个 GGUF 翻译模型。

按硬件条件选择运行方案：

| 硬件条件 | 推荐做法 | 说明 |
|---|---|---|
| **6 GB 及以上独立显卡** | 使用当前 v0.2.0 默认配置（`--set core`） | 显存约 4.6 GB，延迟约 0.35 秒，准确度最高 |
| **4 GB 小显存显卡** | 使用 v0.2.0 代码 + `--set legacy` + `--asr sensevoice` | 显存约 2.5 GB，延迟约 0.2 秒，保留 v0.2.0 工程优化 |
| **无独立显卡（纯 CPU）** | 使用 `--set legacy` + `--asr sensevoice --device cpu`，或回退到 [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) | 内存约 2.5–3.5 GB，延迟约 1.5–4 秒，仅适合语速偏慢的内容；v0.2.0 默认大模型不适合纯 CPU 实时跑 |

> 回退到 0.1 原始代码：`git checkout v0.1.0`（或访问 [版本历史](../CHANGELOG.md) 中的快照链接）。

## 2. 获取代码并安装依赖

```bash
git clone https://github.com/John-Sayer/zdsr-live-interp.git
cd zdsr-live-interp
python -m venv .venv
.venv\Scripts\activate

# 按你的 CUDA 版本调整索引地址
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
```

从 [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp/releases) 下载并安装 `transcribe_cpp-*.whl`，同时下载对应的 Windows 原生包（如 `windows-x86_64-cpu-vulkan.tar.gz`）解压后将 `transcribe.dll` 路径填入 `config.toml` 的 `paths.transcribe_lib`（或直接安装官方 native wheel）。

## 3. 下载模型

```bash
python tools/download_models.py               # 默认核心：VAD + Qwen3-ASR-1.7B GGUF + Hy-MT3-1.8B GGUF
python tools/download_models.py --set legacy  # 轻量旧版：SenseVoice + VAD + HY-MT1.5
python tools/download_models.py --set all     # 加上 PyTorch 版 Qwen3-ASR 和 Qwen3-TTS
```

模型放在 `models/`，不会进 Git。脚本会先列出模型、体积和许可，确认后才下载。

## 4. 准备 llama-server

从 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 Release 下载 `llama-server.exe`，把路径填到 `config.toml` 的 `paths.llama_server`。

程序会按需启动它，并通过 Windows Job Object 绑定生命周期：关闭主窗口时内核会自动结束子进程并释放显存。

## 5. 编译 proccap

首次运行会自动调用系统自带的 `csc.exe` 编译。也可以手动：

```powershell
powershell -ExecutionPolicy Bypass -File native/build.ps1
```

输出是 `native/proccap.exe`，不会进 Git。

## 6. 配置

```bash
copy config.example.toml config.toml
```

常用配置项：

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `paths.models_dir` | `models` | 模型目录，相对仓库根或绝对路径 |
| `paths.proccap` | `native/proccap.exe` | 按进程录音的小工具 |
| `paths.ffmpeg` | `ffmpeg` | ffmpeg 路径 |
| `paths.transcribe_lib` | 空 | `transcribe.dll` 路径（未装 native wheel 时填） |
| `paths.asr_gguf` | `models/Qwen3-ASR-1.7B-Q8_0.gguf` | `transcribe-cpp` 识别模型 |
| `paths.llama_server` | 空 | 留空则必须设置 `mt.url` |
| `paths.gguf` | `models/Hy-MT3-1.8B-Q8_0.gguf` | 翻译模型 |
| `paths.cuda_dll_dir` | 空 | 可选的 CUDA DLL 目录 |
| `paths.runs_dir` | `runs` | 运行记录目录 |
| `asr.engine` | `transcribe-cpp` | `transcribe-cpp`、`qwen` 或 `sensevoice` |
| `asr.backend` | `vulkan` | `transcribe-cpp` 后端：`vulkan`、`cuda`、`auto`、`cpu` |
| `asr.device` | `cuda:0` | VAD 与 PyTorch 推理设备 |
| `asr.silence_ms` | `600` | 停顿多久（毫秒）算一句结束 |
| `asr.smart_chunk` | `true` | 句尾未完结助词软等待合并 |
| `audio.exclude_prefix` | `ZDSR` | 跳过该前缀的进程；空字符串不排除 |
| `mt.url` | 空 | 已有的 OpenAI 兼容翻译服务；设置后不启动 llama-server |
| `mt.port` | `8092` | 本地 llama-server 端口 |
| `mt.model` | `hy-mt3-1.8b` | 请求里的模型名 |
| `mt.timeout` | `6` | 单次翻译超时（秒） |
| `mt.context` | `true` | 是否默认开启上下文翻译 |
| `mt.context_lines` | `3` | 上下文参考句数 |
| `speak.mode` | `zdsr` | `zdsr`、`clone` 或 `none` |
| `speak.zdsr_api` | `http://127.0.0.1:26516/api` | 争渡 Web API |
| `speak.channel` | `1` | 朗读通道号 |

命令行参数会覆盖配置文件。

## 7. 启动

```bash
python live_interp.py --gui
```

Windows 下也可以双击 `start.cmd`。关闭窗口或按 Ctrl+C 退出。

下一步：[使用说明](usage.md)｜[常见问题](troubleshooting.md)
