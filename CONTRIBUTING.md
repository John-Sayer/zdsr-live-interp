# 贡献指南

## 报告问题

在 Issue 中说明：

- Windows 版本、Python 版本和显卡；
- 用的是按进程录音、字幕窗还是文件回放；
- 识别引擎、翻译后端和读屏模式；
- 最小配置和复现步骤；删除录音、转录、译文、本机路径和私有接口地址；
- 期望结果、实际结果和相关日志。

不要提交模型权重、`config.toml`、`runs/`、`native/proccap.exe`、个人音频或私有转录。

## 提交修改

1. Fork 仓库并从 `main` 创建分支。
2. 保持改动聚焦，一个 PR 解决一个问题。
3. 提交前运行：

```powershell
python -m py_compile live_interp.py tools/download_models.py
python tools/check_repo.py
```

4. 如果本机有模型和音频，手动检查：
   - `python live_interp.py --list-sessions` 能看到目标程序；
   - `python live_interp.py --speak none --gui` 能显示字幕；
   - `python live_interp.py --file test.wav --speed 1.0` 能打印延迟。
5. 在 PR 中说明改动、测试结果和延迟/隐私影响。

## 代码风格

- 按进程录音、VAD、ASR、翻译、朗读和字幕保持现有模块边界。
- 模型、音频和运行记录不进入仓库；路径从 `config.toml` 或命令行读取。
- 修改音频捕获、断句或朗读逻辑时，说明是否会影响“不录回读屏声音”和延迟。
- 不把翻译服务改成默认监听 `0.0.0.0`；默认只允许 `127.0.0.1`。

## 许可

提交的贡献按 Apache License 2.0 授权。模型权重和第三方组件仍适用各自许可。
