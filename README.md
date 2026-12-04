# 争渡实时同传（zdsr-live-interp）

简体中文 | [English](README.en.md)

把电脑正在播放的声音（视频、游戏、会议）实时翻译成中文，通过读屏的独立通道朗读，或显示在置顶字幕窗里。音频、识别、翻译全部在本机完成，不联网。

不装争渡也能用：`--speak none --gui` 就是一个本地实时字幕工具。

## 特点

- 按进程录音：使用 Windows Process Loopback，不装虚拟声卡，不影响听原声。
- 自动排除读屏：默认跳过 `ZDSR` 开头的进程，避免把读出来的译文再录回去。
- 本地识别和翻译：fsmn-vad 断句，SenseVoiceSmall 或 Qwen3-ASR 识别，HY-MT1.5 翻译。
- 两种输出：争渡独立通道朗读，或置顶字幕窗显示原文和译文。

## 环境要求

- 64 位 Windows 10 2004 或更高版本
- Python 3.11 或更高版本
- .NET Framework 4.x（系统自带 `csc.exe`）
- NVIDIA 显卡推荐；CPU 也能跑，延迟明显更高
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

首次运行会自动编译 `native/proccap.exe`。运行前至少检查 `config.toml` 里的 `paths.llama_server`、`paths.gguf` 和 `speak.zdsr_api`。

详细的安装、模型下载和配置说明见 [docs/install.md](docs/install.md)。

## 常用命令

| 命令 | 用途 |
|---|---|
| `python live_interp.py --gui` | 字幕窗 + 读屏朗读 |
| `python live_interp.py --app P5R` | 只录指定程序的声音 |
| `python live_interp.py --lang Japanese` | 固定源语言，比自动识别稳 |
| `python live_interp.py --speak none --gui` | 不装争渡，只看字幕 |
| `python live_interp.py --file x.mp4 --speed 1.0` | 按真实速度回放文件，测延迟 |

完整参数见 [docs/usage.md](docs/usage.md)，或运行 `python live_interp.py --help`。

## 实测

31 秒英文、13 句：SenseVoiceSmall 说完到出译文中位 0.18 秒，Qwen3-ASR-1.7B 中位 0.92 秒。真实链路 13 句全部正确，没有把争渡的声音录回去。

数据和测试方法见 [docs/benchmarks.md](docs/benchmarks.md)。

## 注意

- 翻译服务地址写 `127.0.0.1`，不要写 `localhost`；Windows 会先试 IPv6，每次请求多等约 2 秒。
- 争渡重启后进程号会变，按进程名排除，不要按 PID。
- 原文和译文默认写到 `runs/`，加 `--no-record` 关闭；`runs/` 不会进 Git。

更多问题和限制见 [docs/troubleshooting.md](docs/troubleshooting.md)。

## 许可

Apache License 2.0。模型权重不随仓库分发；第三方组件和模型许可见 [NOTICE](NOTICE)。
