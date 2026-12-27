# 实测数据

测试环境：Windows 11，16 GB 独立显卡，全本地运行。

## 端到端回放对比（30 秒英文合成语音）

| 组合 | 显存增量 | 说完到出字（中位 / 最长） |
|---|---|---|
| `transcribe.cpp` (`Qwen3-ASR-1.7B-Q8_0`, Vulkan) + `Hy-MT3-1.8B-Q8_0` | 约 4.6 GB | **0.35 秒 / 1.01 秒** |
| PyTorch `Qwen3-ASR-1.7B` + `HY-MT1.5` | 约 6.0–7.0 GB | 0.92 秒 / 1.76 秒 |
| `SenseVoiceSmall` + `HY-MT1.5` | 约 2.5 GB | 0.18 秒 / 0.28 秒 |

- v0.2.0 默认组合启动预热约 5 秒，首句 0.16 秒出字。
- `Hy-MT3-1.8B-Q8_0` 连续 20 句多语种（英、日、韩）带 3 句上下文测试（HTTP Keep-Alive）：中位 **103 ms**，最大 **195 ms**，0 串句。
- 模仿原声模式（`--speak clone`）：合成耗时约为语音时长的 1.77 倍，说完到播放中位 14 秒。

## 复现命令

```bash
python live_interp.py --file sample.wav --speed 1.0
```
