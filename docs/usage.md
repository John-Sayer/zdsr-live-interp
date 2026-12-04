# 使用说明

## 工作方式

```text
正在播放的声音
  │  proccap.exe（Process Loopback，按进程或排除前缀）
  ▼
16 kHz 单声道 PCM
  │  fsmn-vad 流式断句（200 ms 一块，最长 7 秒）
  ▼
一句完整的话
  │  SenseVoiceSmall（默认）或 Qwen3-ASR-1.7B
  ▼
原文 + 语种
  │  llama-server + HY-MT1.5-1.8B（OpenAI 兼容接口）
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
python live_interp.py --app P5R

# 固定源语言
python live_interp.py --lang Japanese

# 不装争渡，只看字幕
python live_interp.py --speak none --gui

# 按真实速度回放文件，测延迟
python live_interp.py --file x.mp4 --speed 1.0

# 列出当前有声音的程序
python live_interp.py --list-sessions
```

## 全部参数

| 参数 | 说明 |
|---|---|
| `--config` | 配置文件，默认 `./config.toml` |
| `--lang` | 固定源语言，如 `English`、`Japanese`、`Korean`；默认自动识别 |
| `--asr` | 识别引擎：`sensevoice`（默认，快）或 `qwen`（更准，更吃显存） |
| `--device` | 运行设备：`cuda:0` 或 `cpu` |
| `--app` | 只录指定程序，进程名不带 `.exe` |
| `--exclude` | 录全部声音，但排除该前缀的程序；传空字符串不排除 |
| `--mt-model` | 翻译模型名 |
| `--mt-url` | 已有的 OpenAI 兼容翻译服务地址；设置后不启动 llama-server |
| `--context` | 翻译时带上前面的参考（可能更通顺） |
| `--silence-ms` | 停顿多久算一句话说完 |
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
- 录制会议或受版权保护的内容时，请遵守当地法律，必要时加 `--no-record`。

## 模型许可

本仓库不包含模型权重。

- SenseVoiceSmall：FunASR Model License，允许使用、修改、分享，需要署名。
- HY-MT1.5-1.8B：腾讯混元社区许可协议，不适用于欧盟、英国、韩国，且禁止用输出改进其他模型。
- Qwen3-ASR、Qwen3-TTS-12Hz-0.6B-Base、fsmn-vad：Apache-2.0。

在受限地区或不接受该限制，可以把 `mt.url` 指向任意 OpenAI 兼容翻译服务。详见 [NOTICE](../NOTICE)。
