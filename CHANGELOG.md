# 更新日志

## v0.2.0 - 2026-12-26

### 新增
- 新增 `transcribe.cpp`（Vulkan / CUDA / CPU）识别引擎后端，默认使用 `Qwen3-ASR-1.7B-Q8_0.gguf`。
- 新增 `LanguageHysteresis` 多语种防抖动滞回状态机，降低短句误判为中文跳过或语种抖动的概率，空闲 12 秒自动重置语种与上下文。
- 新增低能量纯噪声过滤与孤立字符过滤，减少纯噪声段触发幻觉输出。
- 新增句尾未完结助词软等待合并（`asr.smart_chunk` / `--no-smart-chunk`），改善停顿切句造成的长句截断。
- 新增 Windows 进程组绑定（Job Object，`KILL_ON_JOB_CLOSE`），主进程关闭时由系统内核自动清理 `proccap.exe` 与 `llama-server.exe` 子进程并释放显存。
- 新增 `--version`、`--asr-backend`、`--no-context`、`--context-lines`、`--no-smart-chunk` 参数。

### 修改
- 默认翻译模型更新为 `Hy-MT3-1.8B-Q8_0.gguf`（默认端口 `8092`），默认开启最近 3 句上下文翻译，使用隔离分隔模板与动态 `max_tokens` 限制抑制串句。
- 本地翻译 HTTP 调用改为 Keep-Alive 持久连接并带重试机制，避免短连接重置与超时卡顿。
- `transcribe-cpp` 启动预热调整为 3 秒弱信号，提前完成着色器编译，消除首句冷启动延迟。
- `tools/download_models.py` 默认核心模型集更新为 `fsmn-vad` + `Qwen3-ASR-1.7B-Q8_0.gguf` + `Hy-MT3-1.8B-Q8_0.gguf`，保留 `--set legacy` 下载旧版组合。

## v0.1.0 - 2026-12-09

### 新增
- 初始版本：基于 Windows Process Loopback 按进程录音、fsmn-vad 断句、SenseVoiceSmall / Qwen3-ASR 识别、llama-server 本地翻译与争渡独立通道朗读及置顶字幕窗。
