# 贡献指南

## 报告问题

Issue 请附：Windows 与 Python 版本、显卡情况、使用的识别/翻译/朗读模式、复现步骤与脱敏日志（勿含录音、转录、译文、本机路径或私有地址）。

## 提交 PR

1. 从 `main` 切分支，单次 PR 聚焦单一改动。
2. 严禁提交模型权重、`config.toml`、`runs/`、`native/proccap.exe` 或音频素材。
3. 提交前执行：

```powershell
python -m py_compile live_interp.py tools/download_models.py
python tools/check_repo.py
```

4. 保持本地翻译默认只监听 `127.0.0.1`，不改写为 `0.0.0.0`。

## 许可

贡献内容按 Apache License 2.0 授权。
