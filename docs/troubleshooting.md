# 常见问题

## 已知限制

- 仅支持 64 位 Windows 10 2004+（依赖 Process Loopback）。
- Windows 下采用 VAD 断句后整句推理，非词级流式识别。
- `--speak clone` 合成速度慢于实时（约 1.8x），仅作实验功能。
- 默认语音输出依赖争渡 Web API；其他读屏请用 `--speak none --gui`。

## 常见问题

| 现象 | 原因与处理 |
|---|---|
| 翻译每次多等约 2 秒 | 服务地址误写为 `localhost`（触发 IPv6 解析），改为 `127.0.0.1` |
| 无独显或显存不足 | 用 `tools/download_models.py --set legacy`，启动加 `--asr sensevoice --device cpu`，或切至 `v0.1.0` |
| 捕获不到目标程序 | 先跑 `python live_interp.py --list-sessions` 确认精确进程名（不带 `.exe`） |
| 读屏重启后录回译文 | 排除规则须按进程前缀（`ZDSR`），不可按 PID |
| `.cmd` / `.bat` 运行乱码 | 保持 CRLF 换行并避免中文命令 |

排查建议：依次跑 `--list-sessions`、`--verbose` 与 `--file sample.wav --speed 1.0` 定位卡在录音、识别还是翻译环节。
