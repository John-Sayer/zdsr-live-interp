# 使用说明

## 工作方式

```text
正在播放的声音
  │  proccap.exe（Process Loopback，按进程或排除前缀）
  ▼
16 kHz 单声道 PCM
  │  fsmn-vad 流式断句（200 ms 一块，600 ms 停顿 + 句尾助词软等待合并）
  │  低能量纯噪声过滤
  ▼
一句完整的话
  │  transcribe.cpp (Qwen3-ASR-1.7B GGUF) / PyTorch Qwen3-ASR / SenseVoiceSmall
  │  LanguageHysteresis 多语种防抖动滞回
  ▼
原文 + 稳定语种
  │  llama-server + Hy-MT3-1.8B（HTTP Keep-Alive，默认带最近 3 句上下文防串句）
  ▼
中文译文
  ├─ 争渡 Web API 独立通道朗读
  └─ 置顶字幕窗
```

## 常用示例

```bash
# 字幕窗 + 读屏朗读
python live_interp.py --gui

# 只录指定程序
python live_interp.py --app chrome

# 固定源语言
python live_interp.py --lang Japanese

# 切回轻量极速低显存识别引擎
python live_interp.py --asr sensevoice

# 不装争渡，只看字幕
python live_interp.py --speak none --gui

# 按真实速度回放文件，测延迟
python live_interp.py --file sample.mp4 --speed 1.0

# 列出当前有声音的程序
python live_interp.py --list-sessions
```

## 全部参数

| 参数 | 说明 |
|---|---|
| `--version` | 打印版本号后退出 |
| `--config` | 配置文件，默认 `./config.toml` |
| `--lang` | 固定源语言，如 `English`、`Japanese`、`Korean`；默认自动识别（带防抖） |
| `--asr` | 识别引擎：`transcribe-cpp`（默认）、`qwen`（PyTorch）或 `sensevoice`（轻量极速） |
| `--asr-backend` | `transcribe-cpp` 后端：`vulkan`、`cuda`、`auto` 或 `cpu` |
| `--device` | VAD / PyTorch 运行设备：`cuda:0` 或 `cpu` |
| `--app` | 只录指定程序，进程名不带 `.exe` |
| `--exclude` | 录全部声音，但排除该前缀的程序；传空字符串不排除 |
| `--mt-model` | 翻译模型名 |
| `--mt-url` | 已有的 OpenAI 兼容翻译服务地址；设置后不启动 llama-server |
| `--context` / `--no-context` | 开启或关闭上下文翻译（默认开） |
| `--context-lines` | 上下文参考句数（默认 3） |
| `--silence-ms` | 停顿多久算一句话说完（默认 600） |
| `--no-smart-chunk` | 关闭句尾未完结助词软等待合并 |
| `--file` | 按真实速度回放音频或视频，打印每句延迟 |
| `--speed` | 回放文件的倍速，默认 1.0 |
| `--speak` | 朗读方式：`zdsr`、`clone` 或 `none` |
| `--max-backlog` | 模仿原声时最多积压几句（默认 4 句），超出丢最旧的句子 |
| `--tts-speed` | 模仿原声的播放速度倍数 |
| `--interrupt` | 新译文打断还没念完的旧译文 |
| `--gui` | 显示置顶字幕窗 |
| `--no-record` | 不写 `runs/` 记录 |
| `--verbose` | 打印每一句的详细信息 |
| `--list-sessions` | 列出当前有声音会话的程序后退出 |

## 记录与隐私

- 音频、识别、翻译全部在本机，默认不向外部服务发请求。
- 原文和译文默认写到 `runs/<时间>.md`；加 `--no-record` 关闭。
- `runs/` 已在 `.gitignore` 里。
- 翻译服务只监听 `127.0.0.1`。不要改成 `0.0.0.0` 暴露到局域网。
- `--speak clone` 仅供个人实时辅助听译；不要未经允许克隆、留存或传播他人声音。
- 录制受版权保护或涉密内容时，请遵守当地法律，必要时加 `--no-record`。

## 模型许可

本仓库不包含模型权重。

- Qwen3-ASR-1.7B / GGUF、Hy-MT3-1.8B / GGUF、Qwen3-TTS-12Hz-0.6B-Base、fsmn-vad：Apache-2.0。
- SenseVoiceSmall（可选旧版）：FunASR Model License，允许使用、修改、分享，需要署名。
- HY-MT1.5-1.8B（可选旧版）：腾讯混元社区许可协议，不适用于欧盟、英国、韩国，且禁止用输出改进其他模型。

详见 [NOTICE](../NOTICE)。
