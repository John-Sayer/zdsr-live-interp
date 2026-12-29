# 版本历史

## 版本总览

| 版本 | 默认模型与硬件门槛 | 代码快照 |
|---|---|---|
| **v0.2.3** | 同 v0.2.2；多语种三态动态断句、防碎切保护、孤立单假名过滤与全版本避坑文档 | [v0.2.3](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.2.3) |
| **v0.2.2** | 同 v0.2.1；同步低延迟断句、Keep-Alive 空闲重建与日语助词断句优化 | [v0.2.2](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.2.2) |
| **v0.2.1** | 同 v0.2.0；新增一键安装脚本（便携 Python 3.12）、三档硬件自动适配与中英双语发布压缩包 | [v0.2.1](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.2.1) |
| **v0.2.0** | `transcribe.cpp`（`Qwen3-ASR-1.7B-Q8_0`）+ `Hy-MT3-1.8B-Q8_0`；建议 6 GB+ 独立显卡，保留 `--asr sensevoice` 兼容低配 | [v0.2.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.2.0) |
| **v0.1.0** | `SenseVoiceSmall` + `HY-MT1.5-1.8B`；4 GB 显存可流畅跑，无独显纯 CPU 仅适合慢语速 | [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) |

## v0.2.3 - 2026-12-29

### 新增
- 新增按版本演进的避坑与失败尝试文档 `docs/lessons-learned.md`，并在中英文 README 顶部与文档区挂入入口。
- 新增多语种三态句尾判停（`classify_ending`：强完结直接输出 / 弱停顿等待 `0.70 s` / 强未完结等待 `1.05 s`），覆盖英语、日语及其他语种，未完结时保留原始音频缓冲合并重识别。

### 修改
- 默认静音阈值由 `400 ms` 回调为 `550 ms`，音频首尾保护 `PAD` 由 `0.15 s` 提高至 `0.22 s`，避免日常对话碎切导致 ASR 丢失语境。

### 修复
- 修复孤立单个日文假名碎片（如单字语气词）被送去翻译并打断读屏的问题；最短有效语音门限微调至 `0.40 s`。

## v0.2.2 - 2026-12-29

### 修改
- 本地翻译默认超时调整为 `2.5` 秒，Keep-Alive 连接空闲超过 `3` 秒时主动重建，避免命中服务端回收连接造成超时阻塞。
- 默认静音断句阈值调整为 `400 ms`，句尾未完结软等待窗口调整为 `0.40` 秒，降低交互响应延迟。

### 修复
- 修复日语自动补加末尾句号（`。`）时未完结助词判断失效的问题，剥离末尾句号后再匹配并补入 `の` 助词。

## v0.2.1 - 2026-12-29

### 新增
- 首次一键安装脚本（`setup.cmd` / `scripts/setup.ps1`），自动在 `vendor/python/` 准备独立便携 Python 3.12（不修改系统 `PATH`），支持 `-Profile gpu|gpu-lite|cpu`、`-UseSystemPython`、`-SkipModels`、`-NoShortcut`。
- 安装完成自动生成桌面启动快捷方式。
- `requirements-optional.txt` 拆分可选引擎（`--asr qwen`）与实验克隆语音（`--speak clone`）依赖。
- `tools/build_release_zip.py` 与 GitHub Actions 自动构建脚本，产出顶层精简的中文版与英文版 Windows 用户压缩包并自动附着至 Release。

### 修改
- `tools/download_models.py` 为 `Hy-MT3-1.8B-Q8_0.gguf` 与 `HY-MT1.5-1.8B-Q6_K.gguf` 增加 ModelScope 镜像优先源与 Hugging Face 回退；模型许可确认改为显式输入 `y`/`n`，空回车不再误取消，取消时返回退出码 `2`。
- `start.cmd` 无参数双击默认启用 `--gui`，并在尚未完成安装时输出中文提示。
- `scripts/setup.ps1` 优先通过 pip 安装含内置原生库的 `transcribe-cpp`，GitHub Release 资产解析增加免 API 网页回退与 `.part` 原子下载校验。

### 修复
- 修复 `requirements.txt` 中 `numpy>=2.0` 与 `funasr` 的依赖冲突及重复声明 `torch` 导致覆盖 CUDA 版本的问题。
- 修复 `native/build.ps1` 缺少 UTF-8 BOM 在中文 Windows PowerShell 5.1 下解析失败的问题。
- 修复 `live_interp.py` 在 CPU 模式下向 `llama-server` 传递 `-ngl 99` 的问题，CPU 模式自动改为 `-ngl 0`。
- 修复 pip 本地缓存残留 0 字节文件导致哈希校验失败的问题，安装前自动清理 0 字节损坏缓存并在失败时自动重试。
- 修复英文 Windows 控制台运行 `tools/build_release_zip.py` 与 `tools/download_models.py` 时的 UTF-8 输出编码错误。

## v0.2.0 - 2026-12-26

### 新增
- `transcribe.cpp`（Vulkan / CUDA / CPU）识别后端，默认加载 `Qwen3-ASR-1.7B-Q8_0.gguf`。
- `LanguageHysteresis` 多语种防抖滞回状态机，空闲 12 秒自动重置语种与上下文。
- 低能量纯噪声过滤与孤立字符过滤。
- 句尾未完结助词软等待合并（`asr.smart_chunk` / `--no-smart-chunk`）。
- Windows Job Object（`KILL_ON_JOB_CLOSE`），主进程退出时内核自动清理录音与翻译子进程。
- `--version`、`--asr-backend`、`--no-context`、`--context-lines`、`--no-smart-chunk` 参数。

### 修改
- 默认翻译模型改为 `Hy-MT3-1.8B-Q8_0.gguf`（端口 `8092`），默认带前 3 句上下文防串句模板。
- 本地翻译请求改用 HTTP Keep-Alive 持久连接并带重试。
- `transcribe-cpp` 启动预热调整为 3 秒弱信号，提前完成着色器编译。
- `tools/download_models.py` 默认核心集改为 `fsmn-vad` + `Qwen3-ASR-1.7B-Q8_0.gguf` + `Hy-MT3-1.8B-Q8_0.gguf`，保留 `--set legacy`。

### 修复
- 修复 `native/proccap.cs` 非托管内存与音频事件句柄泄漏，并在 `excludename` 轮询中自动释放已退出进程的音频客户端。
- 修复 `live_interp.py` 空闲重置上下文时的跨线程读写竞态，并在 `Ctrl+C` 与关闭窗口路径中保证幂等收尾。

## v0.1.0 - 2026-12-09

### 新增
- 初始版本：Windows Process Loopback 按进程录音、fsmn-vad 断句、SenseVoiceSmall / Qwen3-ASR 识别、llama-server 本地翻译、争渡独立通道朗读与置顶字幕窗。
