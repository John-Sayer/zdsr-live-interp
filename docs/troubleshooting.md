# 常见问题与已知限制

## 已知限制

- **仅 Windows**：依赖 Process Loopback 和 Windows 音频栈。
- **不是流式识别**：Qwen3-ASR 的流式接口只支持 vLLM，Windows 不能用；这里是 VAD 断句后整句识别，延迟从“说完一句”算起。
- **模仿原声比实时慢**：Qwen3-TTS 在 Windows 上没有 vLLM / flash-attn，合成速度约为语音时长的 1.8 倍；积压超过 `--max-backlog` 会丢最旧的句子。
- **默认朗读依赖争渡**：音色和语速在争渡的“API 通道管理”里调；其他读屏用 `--speak none --gui`。
- **实测环境**：Windows 11 + NVIDIA 显卡；其他配置未验证。

## 踩过的坑

1. URL 写 `localhost` 每次请求多等约 2 秒（Windows 先试 IPv6）。一律写 `127.0.0.1`。
2. LM Studio 的转发层会随机报 `Channel Error` / 400 / 连接重置，还会卡十几秒；改用 llama-server 直接跑 GGUF 后零失败。
3. 内存不足时 Qwen3-ASR 加载会报 `os error 1450`：系统可用的提交内存不够，内存紧张就用默认的 SenseVoice。
4. 争渡有多个会出声的进程、分属两棵进程树，系统接口一次只能排除一棵；所以改成“只录非 ZDSR 的程序再混音”。
5. 争渡重启后进程号会变，按名字排除，不要按 PID。
6. `.cmd` / `.bat` 必须用 CRLF、尽量不含中文，否则 cmd 可能读乱。

## 排查顺序

1. 先运行 `python live_interp.py --list-sessions`，确认能看见目标程序。
2. 加 `--verbose` 看每一句的识别、翻译和朗读耗时。
3. 用 `--file` 回放固定音频，排除实时录音的影响。
4. 显存或内存不足时，换回 `--asr sensevoice`，或把 `asr.device` 改成 `cpu` 对比。
