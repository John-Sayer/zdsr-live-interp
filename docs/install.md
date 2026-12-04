# 安装与配置

## 1. 准备环境

- 64 位 Windows 10 2004 或更高版本（Process Loopback 需要）。
- Python 3.11 或更高版本。
- .NET Framework 4.x：系统自带 `csc.exe`，用于编译 `proccap.cs`。
- NVIDIA 显卡推荐；CPU 也能跑，但延迟明显更高。
- ffmpeg：仅 `--file` 回放时用到，已加入 PATH 就写 `ffmpeg`。
- llama.cpp 的 `llama-server.exe` 和一个 GGUF 翻译模型。

## 2. 获取代码并安装依赖

```bash
git clone https://github.com/John-Sayer/zdsr-live-interp.git
cd zdsr-live-interp
python -m venv .venv
.venv\Scripts\activate

# 按你的 CUDA 版本改 cu128
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
```

## 3. 下载模型

```bash
python tools/download_models.py            # 核心：SenseVoice + VAD + HY-MT1.5
python tools/download_models.py --set all  # 加上 Qwen3-ASR 和 Qwen3-TTS
```

模型放在 `models/`，不会进 Git。脚本会先列出模型、体积和许可，确认后才下载。

## 4. 准备 llama-server

从 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 Release 下载 `llama-server.exe`，把路径填到 `config.toml` 的 `paths.llama_server`。

程序会按需启动它，退出时关闭；如果已经有同端口的服务在跑，会直接复用。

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

至少检查这三项：

| 配置项 | 说明 |
|---|---|
| `paths.llama_server` | `llama-server.exe` 的路径 |
| `paths.gguf` | 翻译模型路径，默认 `models/HY-MT1.5-1.8B-Q6_K.gguf` |
| `speak.zdsr_api` | 争渡 Web API 地址，默认 `http://127.0.0.1:26516/api` |

完整配置项：

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `paths.models_dir` | `models` | 模型目录，相对仓库根或绝对路径 |
| `paths.proccap` | `native/proccap.exe` | 按进程录音的小工具 |
| `paths.ffmpeg` | `ffmpeg` | ffmpeg 路径 |
| `paths.llama_server` | 空 | 留空则必须设置 `mt.url` |
| `paths.gguf` | `models/HY-MT1.5-1.8B-Q6_K.gguf` | 翻译模型 |
| `paths.cuda_dll_dir` | 空 | 可选的 CUDA DLL 目录 |
| `paths.runs_dir` | `runs` | 运行记录目录 |
| `asr.engine` | `sensevoice` | `sensevoice` 或 `qwen` |
| `asr.device` | `cuda:0` | `cuda:0` 或 `cpu` |
| `audio.exclude_prefix` | `ZDSR` | 跳过该前缀的进程；空字符串不排除 |
| `mt.url` | 空 | 已有的 OpenAI 兼容翻译服务；设置后不启动 llama-server |
| `mt.port` | `8091` | 本地 llama-server 端口 |
| `mt.model` | `hy-mt1.5-1.8b` | 请求里的模型名 |
| `mt.timeout` | `10` | 单次翻译超时（秒） |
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
