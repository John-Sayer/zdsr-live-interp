# 常见问题与已知限制

## 已知限制

- **仅 Windows**：依赖 Process Loopback 和 Windows 音频栈。
- **不是流式识别**：Qwen3-ASR 的官方流式接口依赖 Linux vLLM；Windows 端采用 VAD 双阈值断句后整句高速推理，延迟从“说完一句”算起。
- **模仿原声比实时慢**：Qwen3-TTS 在 Windows 端合成速度约为语音时长的 1.8 倍；积压超过 `--max-backlog` 会丢最旧的句子。
- **默认朗读依赖争渡**：音色和语速在争渡的“API 通道管理”里调；其他读屏用 `--speak none --gui`。

## 已知问题与处理

1. URL 写 `localhost` 每次请求多等约 2 秒（Windows 先试 IPv6）。一律写 `127.0.0.1`。
2. Windows 本机 `127.0.0.1` 短连接可能偶发重置（WinError 10054）或卡死超时；v0.2.0 已改用 HTTP Keep-Alive 持久连接并带重试。
3. 纯噪声段可能诱发 ASR 幻觉；已内置低能量门限过滤，尽量避免在无声高底噪环境下关闭过滤。
4. 强关命令行窗口时旧版可能残留子进程占显存；v0.2.0 通过 Windows Job Object（`KILL_ON_JOB_CLOSE`）绑定子进程，主进程退出时内核自动回收。
5. 争渡有多个会出声的进程、分属两棵进程树，系统接口一次只能排除一棵；所以采用“只录非 ZDSR 的程序再混音”，且按进程名排除而非 PID。
6. `.cmd` / `.bat` 必须用 CRLF、尽量不含中文，否则 cmd 可能读乱。

## 排查顺序

1. 先运行 `python live_interp.py --list-sessions`，确认能看见目标程序。
2. 加 `--verbose` 看每一句的识别、翻译和朗读耗时。
3. 用 `--file` 回放固定音频，排除实时录音的影响。
4. 显存紧张时，可切回 `--asr sensevoice`，或将 `asr.backend` / `asr.device` 改为 `cpu` 对比。
