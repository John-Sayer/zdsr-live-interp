# 争渡实时同传（zdsr-live-interp）

简体中文 | [English](README.en.md) | [避坑记录](docs/lessons-learned.md) | [版本历史](CHANGELOG.md)

Windows 本地实时同声传译工具：按进程捕获正在播放的系统音频，在本地完成断句、识别与翻译，通过争渡读屏独立通道朗读或以置顶字幕窗显示。全程离线，无需虚拟声卡，自动跳过读屏自身进程防止回声循环。

不安装争渡时，使用 `--speak none --gui` 可直接作为本地实时字幕工具。

## 硬件与版本选择

| 硬件条件 | 推荐方案 | 显存 / 内存与延迟 |
|---|---|---|
| 6 GB 及以上独立显卡 | 当前 **v0.2.0** 默认（`transcribe.cpp` + `Qwen3-ASR-1.7B-Q8_0` + `Hy-MT3-1.8B-Q8_0`） | 显存约 4.6 GB，中位延迟约 0.35 秒，带 3 句上下文 |
| 4 GB 小显存显卡 | 留在 **v0.2.0**，`--set legacy` 下旧模型，启动加 `--asr sensevoice` | 显存约 2.5 GB，延迟约 0.2 秒 |
| 无独立显卡（纯 CPU） | 留在 **v0.2.0** 加 `--asr sensevoice --device cpu`，或切换至 [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) | 内存约 2.5–3.5 GB，延迟约 1.5–4 秒，仅适合慢语速 |

v0.2.0 默认组合不适合纯 CPU 实时运行（通常 >5 秒）。如需原始 0.1 代码与文档，直接访问 [v0.1.0 代码快照](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) 或运行 `git checkout v0.1.0`。

## 核心能力

- **无虚拟声卡按进程录音**：基于 Windows Process Loopback，支持只录单进程（`--app`）或排除指定前缀（默认排除 `ZDSR`）。
- **多语种识别与防错**：fsmn-vad 断句结合句尾未完结助词软等待合并、低能量纯噪声过滤与多语种防抖滞回，减少短句误判为中文跳过。
- **上下文翻译与进程回收**：`llama-server` 经 HTTP Keep-Alive 运行 `Hy-MT3-1.8B`，默认带前 3 句背景防串句；通过 Windows Job Object 绑定子进程，关窗时内核自动结束子进程并释放显存。

## 快速开始

环境要求：64 位 Windows 10 2004+、.NET Framework 4.x（系统自带）。

### 一键安装（推荐）

1. 前往 [Releases](https://github.com/John-Sayer/zdsr-live-interp/releases) 下载最新中文版压缩包（`*-win-zh.zip`）并解压到本地目录（也可在本页点击 `Code` -> `Download ZIP`）。
2. 双击根目录的 `01_首次安装.cmd`（源码包为 `setup.cmd`）。若 Windows 弹出「Windows 已保护你的电脑」安全提示，先点击或按 Tab 定位到「更多信息」回车，再选择「仍要运行」。
3. 脚本会在项目目录内自动下载独立便携版 Python 3.12（不改动系统环境变量）、检测显卡并安装对应依赖与推理组件、生成 `config.toml`。
4. 最后一步会列出需要下载的第三方模型及其许可协议，确认后输入 `y` 并回车开始下载（标准显卡版约 4 GB，轻量 / CPU 版约 2.3 GB）。
5. 安装完成后，双击桌面自动生成的「争渡实时同传」快捷方式，或双击目录里的 `start.cmd` 即可启动（默认同时开启读屏独立通道朗读与置顶字幕窗）。

### 手动安装

如需手动配置环境或查看全部配置项，见 [安装与配置](docs/install.md)。

## 常用参数

| 命令 | 作用 |
|---|---|
| `python live_interp.py --gui` | 读屏朗读 + 置顶字幕窗 |
| `python live_interp.py --app chrome` | 只录指定进程 |
| `python live_interp.py --lang Japanese` | 固定源语言 |
| `python live_interp.py --asr sensevoice` | 切回轻量识别引擎 |
| `python live_interp.py --speak none --gui` | 仅显示字幕 |

全部参数见 [使用说明](docs/usage.md) 或运行 `python live_interp.py --help`。

## 文档与许可

- [安装与配置](docs/install.md)｜[使用说明](docs/usage.md)｜[避坑记录](docs/lessons-learned.md)｜[实测数据](docs/benchmarks.md)｜[常见问题](docs/troubleshooting.md)｜[版本历史](CHANGELOG.md)
- 代码采用 Apache License 2.0，不含模型权重；第三方组件与模型许可见 [NOTICE](NOTICE)。
