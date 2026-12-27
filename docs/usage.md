# 使用说明

## 处理链路

```text
系统音频 → proccap.exe (Process Loopback, 16 kHz PCM)
  → fsmn-vad (600 ms 停顿 + 句尾助词软等待) + 低能量噪声过滤
  → transcribe.cpp (Qwen3-ASR-1.7B GGUF) / qwen / sensevoice + 语种防抖滞回
  → llama-server (Hy-MT3-1.8B, Keep-Alive, 前 3 句上下文)
  → 争渡 Web API 独立通道朗读 / 置顶字幕窗
```

## 全部参数

| 参数 | 说明 |
|---|---|
| `--version` | 显示版本号 |
| `--config` | 指定配置文件（默认 `./config.toml`） |
| `--lang` | 固定源语言（如 `Japanese`、`English`、`Korean`）；默认自动识别 |
| `--asr` | `transcribe-cpp`（默认）/ `qwen` / `sensevoice` |
| `--asr-backend` | `transcribe-cpp` 后端：`vulkan` / `cuda` / `auto` / `cpu` |
| `--device` | VAD 与 PyTorch 设备：`cuda:0` / `cpu` |
| `--app` | 仅捕获指定进程（不带 `.exe`） |
| `--exclude` | 排除指定前缀进程；空字符串表示不排除 |
| `--mt-model` / `--mt-url` | 翻译模型名 / 已有 OpenAI 兼容服务地址 |
| `--context` / `--no-context` | 开关上下文翻译（默认开） |
| `--context-lines` | 上下文参考句数（默认 3） |
| `--silence-ms` | 断句静音阈值（默认 600） |
| `--no-smart-chunk` | 关闭句尾未完结助词软等待合并 |
| `--file` / `--speed` | 回放音视频文件及倍速（默认不出声并打印延迟） |
| `--speak` | `zdsr`（默认）/ `clone`（实验，慢于实时）/ `none` |
| `--max-backlog` / `--tts-speed` | `clone` 模式最大积压句数 / 播速倍数 |
| `--interrupt` | 新译文打断未念完的旧译文 |
| `--gui` | 显示置顶字幕窗（左键拖动、滚轮调字号、右键或 Esc 关闭） |
| `--no-record` | 不写入 `runs/` 记录 |
| `--verbose` | 终端打印每句原文、译文与耗时 |
| `--list-sessions` | 列出当前有音频会话的程序 |

## 隐私与安全边界

- 音频、识别、翻译全部在本机执行，本地翻译服务仅监听 `127.0.0.1`。
- 原文与译文默认写入 `runs/<时间>.md`（已加入 `.gitignore`），传 `--no-record` 关闭。
- `--speak clone` 仅限个人实时辅助听译，勿未经许可克隆或传播他人声音。
- 第三方组件与模型许可详见 [NOTICE](../NOTICE)。
