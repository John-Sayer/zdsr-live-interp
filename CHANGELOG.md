# 版本历史

## 版本总览

| 版本 | 默认模型与硬件门槛 | 代码快照 |
|---|---|---|
| **v0.2.0** | `transcribe.cpp`（`Qwen3-ASR-1.7B-Q8_0`）+ `Hy-MT3-1.8B-Q8_0`；建议 6 GB+ 独立显卡，保留 `--asr sensevoice` 兼容低配 | [v0.2.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.2.0) |
| **v0.1.0** | `SenseVoiceSmall` + `HY-MT1.5-1.8B`；4 GB 显存可流畅跑，无独显纯 CPU 仅适合慢语速 | [v0.1.0](https://github.com/John-Sayer/zdsr-live-interp/tree/v0.1.0) |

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
