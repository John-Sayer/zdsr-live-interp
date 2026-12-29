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
import shutil
import sys

# 每个任务格式：(主源列表, 本地目标相对路径, 体积说明, 许可说明)
# 源项格式：("ms_dir", repo) | ("ms_file", repo, filename) | ("hf_file", repo, filename)
CORE = [
    (
        [("ms_dir", "iic/speech_fsmn_vad_zh-cn-16k-common-pytorch")],
        "iic__speech_fsmn_vad_zh-cn-16k-common-pytorch",
        "约 2 MB",
        "Apache-2.0",
    ),
    (
        [("hf_file", "handy-computer/Qwen3-ASR-1.7B-gguf", "Qwen3-ASR-1.7B-Q8_0.gguf")],
        "Qwen3-ASR-1.7B-Q8_0.gguf",
        "约 2.1 GB",
        "Apache-2.0",
    ),
    (
        [
            ("ms_file", "Tencent-Hunyuan/Hy-MT3-1.8B-GGUF", "Hy-MT3-1.8B-Q8_0.gguf"),
            ("hf_file", "tencent/Hy-MT3-1.8B-GGUF", "Hy-MT3-1.8B-Q8_0.gguf"),
        ],
        "Hy-MT3-1.8B-Q8_0.gguf",
        "约 1.9 GB",
        "Apache-2.0",
    ),
]
LEGACY = [
    (
        [("ms_dir", "iic/SenseVoiceSmall")],
        "iic__SenseVoiceSmall",
        "约 0.9 GB",
        "FunASR Model License",
    ),
    (
        [("ms_dir", "iic/speech_fsmn_vad_zh-cn-16k-common-pytorch")],
        "iic__speech_fsmn_vad_zh-cn-16k-common-pytorch",
        "约 2 MB",
        "Apache-2.0",
    ),
    (
        [
            ("ms_file", "Tencent-Hunyuan/HY-MT1.5-1.8B-GGUF", "HY-MT1.5-1.8B-Q6_K.gguf"),
            ("hf_file", "tencent/HY-MT1.5-1.8B-GGUF", "HY-MT1.5-1.8B-Q6_K.gguf"),
        ],
        "HY-MT1.5-1.8B-Q6_K.gguf",
        "约 1.4 GB",
        "Tencent HY Community License（不适用于欧盟、英国、韩国）",
    ),
]
QWEN_ASR = [
    (
        [("ms_dir", "Qwen/Qwen3-ASR-1.7B")],
        "Qwen__Qwen3-ASR-1.7B",
        "约 4.5 GB",
        "Apache-2.0",
    ),
]
QWEN_TTS = [
    (
        [("ms_dir", "Qwen/Qwen3-TTS-12Hz-0.6B-Base")],
        "Qwen3-TTS-12Hz-0.6B-Base",
        "约 1.8 GB",
        "Apache-2.0",
    ),
]

EXIT_CANCELLED = 2


def pick(choice):
    if choice == "legacy":
        return list(LEGACY)
    jobs = list(CORE)
    if choice in ("asr", "all"):
        jobs += QWEN_ASR
    if choice in ("tts", "all"):
        jobs += QWEN_TTS
    return jobs


def confirm_license():
    """显式确认第三方模型许可：空回车不自动取消，避免误按导致漏下模型。"""
    while True:
        try:
            ans = input("请输入 y 并回车表示同意上述许可并开始下载，输入 n 并回车取消：").strip().lower()
        except EOFError:
            return False
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
            return False
        print("未收到有效输入。请输入字母 y 后回车继续，或输入 n 后回车取消。", flush=True)


def _download_hf_file(repo, filename, dest):
    from huggingface_hub import hf_hub_download

    endpoints = []
    current = os.environ.get("HF_ENDPOINT", "").strip()
    if current:
        endpoints.append(current)
    for fallback in ("https://hf-mirror.com", "https://huggingface.co"):
        if fallback not in endpoints:
            endpoints.append(fallback)

    last_err = None
    for ep in endpoints:
        try:
            print(f"尝试从 {ep} 下载 {repo}/{filename} ……", flush=True)
            hf_hub_download(repo_id=repo, filename=filename, local_dir=dest, endpoint=ep)
            return
        except Exception as ex:  # noqa: BLE001
            last_err = ex
            print(f"从 {ep} 下载失败：{ex}", file=sys.stderr, flush=True)
    raise last_err


def _download_ms_file(repo, filename, dest):
    from modelscope.hub.file_download import model_file_download

    target = os.path.join(dest, filename)
    print(f"尝试从 ModelScope 下载 {repo}/{filename} ……", flush=True)
    got = model_file_download(model_id=repo, file_path=filename, local_dir=dest)
    if got and os.path.abspath(got) != os.path.abspath(target) and os.path.exists(got):
        shutil.copy2(got, target)


def _download_ms_dir(repo, local_name, dest):
    from modelscope import snapshot_download

    snapshot_download(repo, local_dir=os.path.join(dest, local_name))


def download(job, dest):
    sources, local_name, size, license_name = job
    target = os.path.join(dest, local_name)
    primary_repo = sources[0][1]
    print(f"\n== {primary_repo}  ({size}, {license_name})", flush=True)

    is_dir = sources[0][0] == "ms_dir"
    if not is_dir and os.path.isfile(target) and os.path.getsize(target) > 1024 * 1024:
        print(f"已存在，跳过：{target}", flush=True)
        return
    if is_dir and os.path.isdir(target) and any(os.scandir(target)):
        print(f"目录已存在，校验补全：{target}", flush=True)

    last_err = None
    for src in sources:
        kind = src[0]
        try:
            if kind == "ms_dir":
                _download_ms_dir(src[1], local_name, dest)
            elif kind == "ms_file":
                _download_ms_file(src[1], src[2], dest)
            elif kind == "hf_file":
                _download_hf_file(src[1], src[2], dest)
            return
        except ImportError:
            raise
        except Exception as ex:  # noqa: BLE001
            last_err = ex
            print(f"源 {src[1]} 失败，尝试下一个可用源：{ex}", file=sys.stderr, flush=True)
    raise last_err


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["core", "legacy", "asr", "tts", "all"], default="core")
    ap.add_argument("--dest", default="models", help="模型存放目录")
    ap.add_argument("--yes", action="store_true", help="跳过交互确认（仅限已明确同意许可的自动化场景）")
    args = ap.parse_args()

    dest = os.path.abspath(args.dest)
    os.makedirs(dest, exist_ok=True)
    jobs = pick(args.set)

    print("将下载以下模型：")
    for sources, local_name, size, license_name in jobs:
        print(f"  - {sources[0][1]} -> {os.path.join(dest, local_name)}  ({size})")
        print(f"    许可：{license_name}")
    print("\n模型权重由各模型仓库提供，适用各自许可；本仓库不转存、不再分发。")

    if not args.yes and not confirm_license():
        print("已取消模型下载。")
        return EXIT_CANCELLED

    for job in jobs:
        try:
            download(job, dest)
        except ImportError as ex:
            print(f"缺少依赖：{ex}。请先 pip install modelscope huggingface_hub", file=sys.stderr)
            return 1
        except Exception as ex:  # noqa: BLE001
            print(f"下载失败：{job[0][0][1]}\n{ex}", file=sys.stderr)
            return 1

    print("\n完成。模型在", dest)
    if args.set == "legacy":
        print("提示：请将 config.toml 中 paths.gguf 设为 models/HY-MT1.5-1.8B-Q6_K.gguf，启动时加 --asr sensevoice。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
