# 安全策略

## 报告漏洞

勿在公开 Issue 粘贴录音、转录、译文、本机路径或私有地址。请通过 GitHub 私密漏洞报告提交：

https://github.com/John-Sayer/zdsr-live-interp/security/advisories/new

## 范围

- 按进程录音越界或录回读屏自身音频；
- 本地服务被暴露至非 `127.0.0.1` 地址；
- 日志或 `runs/` 泄露路径与音频内容；
- `proccap.cs` 句柄与内存安全问题；
- 模型下载与构建链风险。

不在范围：上游模型/框架自身漏洞、识别或翻译质量、专有读屏软件问题。
