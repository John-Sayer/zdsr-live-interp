# 争渡实时同传（zdsr-live-interp）

简体中文 | [English](README.en.md) | [版本历史（含 v0.1.0 入口）](CHANGELOG.md)

把电脑正在播放的音频实时翻译成中文，通过读屏独立通道朗读，或显示在置顶字幕窗里。音频捕获、语音识别和翻译全部在本机完成，不联网。

不装争渡也能用：`--speak none --gui` 就是一个本地实时字幕工具。

## 版本选择与硬件需求

不同配置对应的推荐用法如下：

| 你的硬件条件 | 推荐版本与启动方式 | 预期资源与延迟 |
|---|---|---|
| **6 GB 及以上独立显卡**（推荐） | 直接用当前 **v0.2.0** 默认配置（`Qwen3-ASR-1.7B-Q8_0` + `Hy-MT3-1.8B-Q8_0`） | 显存约 4.6 GB，说完到出字约 0.35 秒，多语种准确度高且带 3 句上下文 |
| **4 GB 小显存显卡** | 留在 **v0.2.0**，运行 `download_models.py --set legacy`，启动加 `--asr sensevoice` | 显存约 2.5 GB，延迟约 0.2 秒，保留 v0.2.0 进程回收与防抖动 |
| **无独立显卡（纯 CPU）** | 留在 **v0.2.0** 加 `--asr sensevoice --device cpu`，或直接跳转到 [v0.1.0 轻量版](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) | 内存约 2.5–3.5 GB，延迟约 1.5–4 秒，仅适合语速偏慢的内容 |

- **v0.2.0 默认方案不适合纯 CPU 实时使用**：`Qwen3-ASR-1.7B` 与 `Hy-MT3-1.8B` 在纯 CPU 下延迟通常超过 5–10 秒，无法跟上正常语速。
- **需要回看或使用 0.1 原始版本**：直接访问 [v0.1.0 代码快照](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0)，或本地执行 `git checkout v0.1.0`。完整变更记录见 [CHANGELOG.md](CHANGELOG.md)。

## 特点

- 按进程录音：使用 Windows Process Loopback，不装虚拟声卡，不影响听原声。
- 自动排除读屏：默认跳过 `ZDSR` 开头的进程，避免把读出来的译文再录回去。
- 本地多语种识别与防抖：fsmn-vad 断句结合未完结助词软等待拼接、低能量纯噪声过滤；默认通过 `transcribe.cpp` 运行 `Qwen3-ASR-1.7B`（GGUF），内置多语种滞回防抖，也保留 PyTorch Qwen3-ASR 与 SenseVoiceSmall 引擎。
- 带上下文防串句翻译：默认由 `llama-server` 运行 `Hy-MT3-1.8B`，使用 HTTP Keep-Alive 持久连接与隔离分隔模板，默认携带最近 3 句上下文。
- 进程组自动回收：通过 Windows Job Object 绑定子进程，关闭窗口时内核自动结束录音与翻译子进程并释放显存。
- 两种输出：争渡独立通道朗读，或置顶字幕窗显示原文和译文。

## 环境要求

- 64 位 Windows 10 2004 或更高版本
- Python 3.11 或更高版本
- .NET Framework 4.x（系统自带 `csc.exe`）
- 6 GB 及以上支持 Vulkan 或 CUDA 的独立显卡推荐；低显存或纯 CPU 请按上方硬件表选择 `--asr sensevoice` 或 `v0.1.0`
- `transcribe.cpp` Python 绑定与对应原生库（默认引擎），或使用 `--asr sensevoice` / `--asr qwen`
- llama.cpp 的 `llama-server.exe` 和一个 GGUF 翻译模型
- ffmpeg（仅 `--file` 回放需要）

## 快速开始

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

首次运行会自动编译 `native/proccap.exe`。运行前请检查 `config.toml` 里的 `paths.transcribe_lib`、`paths.asr_gguf`、`paths.llama_server`、`paths.gguf` 和 `speak.zdsr_api`。

详细的安装、模型下载和配置说明见 [docs/install.md](docs/install.md)，版本历史见 [CHANGELOG.md](CHANGELOG.md)。

## 常用命令

| 命令 | 用途 |
|---|---|
| `python live_interp.py --gui` | 字幕窗 + 读屏朗读 |
| `python live_interp.py --app chrome` | 只录指定程序的声音 |
| `python live_interp.py --lang Japanese` | 固定源语言 |
| `python live_interp.py --asr sensevoice` | 切回轻量极速识别引擎（低显存/CPU 用） |
| `python live_interp.py --speak none --gui` | 不装争渡，只看字幕 |
| `python live_interp.py --file sample.mp4 --speed 1.0` | 按真实速度回放文件，测延迟 |

完整参数见 [docs/usage.md](docs/usage.md)，或运行 `python live_interp.py --help`。

## 实测

- 30 秒英文合成语音回放：`transcribe.cpp`（Vulkan，`Qwen3-ASR-1.7B-Q8_0`）+ `Hy-MT3-1.8B-Q8_0` 整套显存约 4.6 GB，启动约 5 秒，说完到出译文中位 0.35 秒（最长 1.01 秒）。
- 连续 20 句多语种带 3 句上下文翻译（Keep-Alive）：中位 103 毫秒，最大 195 毫秒，0 串句。

数据和测试方法见 [docs/benchmarks.md](docs/benchmarks.md)。

## 注意

- 翻译服务地址写 `127.0.0.1`，不要写 `localhost`；Windows 会先试 IPv6，每次请求多等约 2 秒。
- 争渡重启后进程号会变，按进程名排除，不要按 PID。
- 原文和译文默认写到 `runs/`，加 `--no-record` 关闭；`runs/` 不会进 Git。

更多问题和限制见 [docs/troubleshooting.md](docs/troubleshooting.md)。

## 许可

Apache License 2.0。模型权重不随仓库分发；第三方组件和模型许可见 [NOTICE](NOTICE)。
