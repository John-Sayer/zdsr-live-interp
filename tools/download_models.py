#!/usr/bin/env python3
"""把默认模型下载到 models/。

默认下载 v0.2.0 核心一组：
  - fsmn-vad（流式断句）
  - Qwen3-ASR-1.7B-Q8_0.gguf（用于 transcribe.cpp）
  - Hy-MT3-1.8B-Q8_0.gguf（用于 llama-server）

其他可选组合：--set legacy（SenseVoiceSmall + HY-MT1.5）、asr（PyTorch 版 Qwen3-ASR）、
tts（模仿原声 Qwen3-TTS）、all（全部）。

权重来自公开模型仓库，适用各自的许可；本仓库不转存、不再分发。
"""
import argparse
import os
import sys

CORE = [
    ("ms", "iic/speech_fsmn_vad_zh-cn-16k-common-pytorch",
     "iic__speech_fsmn_vad_zh-cn-16k-common-pytorch", "约 2 MB", "Apache-2.0"),
    ("hf", "handy-computer/Qwen3-ASR-1.7B-gguf", "Qwen3-ASR-1.7B-Q8_0.gguf",
     "约 2.1 GB", "Apache-2.0"),
    ("hf", "tencent/Hy-MT3-1.8B-GGUF", "Hy-MT3-1.8B-Q8_0.gguf",
     "约 1.9 GB", "Apache-2.0"),
]
LEGACY = [
    ("ms", "iic/SenseVoiceSmall", "iic__SenseVoiceSmall", "约 0.9 GB",
     "FunASR Model License"),
    ("ms", "iic/speech_fsmn_vad_zh-cn-16k-common-pytorch",
     "iic__speech_fsmn_vad_zh-cn-16k-common-pytorch", "约 2 MB", "Apache-2.0"),
    ("hf", "tencent/HY-MT1.5-1.8B-GGUF", "HY-MT1.5-1.8B-Q6_K.gguf", "约 1.4 GB",
     "Tencent HY Community License（不适用于欧盟、英国、韩国）"),
]
QWEN_ASR = [
    ("ms", "Qwen/Qwen3-ASR-1.7B", "Qwen__Qwen3-ASR-1.7B", "约 4.5 GB", "Apache-2.0"),
]
QWEN_TTS = [
    ("ms", "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
     "Qwen3-TTS-12Hz-0.6B-Base", "约 1.8 GB", "Apache-2.0"),
]


def pick(choice):
    if choice == "legacy":
        return list(LEGACY)
    jobs = list(CORE)
    if choice in ("asr", "all"):
        jobs += QWEN_ASR
    if choice in ("tts", "all"):
        jobs += QWEN_TTS
    return jobs


def confirm(prompt):
    try:
        return input(prompt + " [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def download(job, dest):
    kind, repo, name, size, license_name = job
    print(f"\n== {repo}  ({size}, {license_name})", flush=True)
    if kind == "ms":
        from modelscope import snapshot_download
        snapshot_download(repo, local_dir=os.path.join(dest, name))
    else:
        from huggingface_hub import hf_hub_download
        hf_hub_download(repo_id=repo, filename=name, local_dir=dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["core", "legacy", "asr", "tts", "all"], default="core")
    ap.add_argument("--dest", default="models", help="模型存放目录")
    ap.add_argument("--yes", action="store_true", help="不再逐项确认")
    args = ap.parse_args()

    dest = os.path.abspath(args.dest)
    os.makedirs(dest, exist_ok=True)
    jobs = pick(args.set)

    print("将下载以下模型：")
    for _, repo, name, size, license_name in jobs:
        print(f"  - {repo} -> {os.path.join(dest, name)}  ({size})")
        print(f"    许可：{license_name}")
    print("\n模型权重由各模型仓库提供，适用各自许可；本仓库不转存、不再分发。")

    if not args.yes and not confirm("继续？"):
        print("已取消。")
        return 0

    for job in jobs:
        try:
            download(job, dest)
        except ImportError as ex:
            print(f"缺少依赖：{ex}。请先 pip install modelscope huggingface_hub", file=sys.stderr)
            return 1
        except Exception as ex:  # noqa: BLE001
            print(f"下载失败：{job[1]}\n{ex}", file=sys.stderr)
            return 1

    print("\n完成。模型在", dest)
    if args.set == "legacy":
        print("提示：请将 config.toml 中 paths.gguf 设为 models/HY-MT1.5-1.8B-Q6_K.gguf，启动时加 --asr sensevoice。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
