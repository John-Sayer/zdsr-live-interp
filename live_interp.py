#!/usr/bin/env python3
"""实时同传：抓取电脑正在播放的声音（可排除读屏自身）→ 断句 → 识别 → 翻成中文 → 朗读或字幕。

链路：按进程环回录音（Process Loopback，Windows 10 2004+，不用虚拟声卡）
      → fsmn-vad 流式断句 → SenseVoiceSmall / Qwen3-ASR 识别
      → 兼容 OpenAI 接口的本地翻译服务（默认 llama-server + HY-MT1.5-1.8B）
      → 读屏独立通道朗读 / 置顶字幕窗 / 模仿原声（实验）

用法：
    python live_interp.py --gui                 # 字幕窗 + 默认朗读方式
    python live_interp.py --lang Japanese       # 固定源语言，识别更准
    python live_interp.py --app P5R             # 只录某个程序的声音
    python live_interp.py --file test.wav --speak none --verbose   # 回放文件测延迟

配置见 config.example.toml。命令行参数会覆盖配置文件。
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from math import gcd
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

ROOT = Path(__file__).resolve().parent
SR = 16000              # 全链路统一 16k 单声道
CHUNK_MS = 200          # VAD 每次吃 200ms
MAX_SEG = 7.0           # 一句最长 7 秒，超了在最安静处硬切
PAD = 0.15              # 句子前后各多留 0.15 秒
PARTIAL_EVERY = 1.0     # 说话中每 1 秒刷新一次原文预览

DEFAULTS = {
    "paths": {
        "models_dir": "models",  # 相对仓库根；空 = 交给上游库自动下载
        "proccap": "native/proccap.exe",
        "ffmpeg": "ffmpeg",      # 在 PATH 里就写 ffmpeg，否则写完整路径
        "llama_server": "",
        "gguf": "models/HY-MT1.5-1.8B-Q6_K.gguf",
        "cuda_dll_dir": "",
        "runs_dir": "runs",
    },
    "asr": {"engine": "sensevoice", "device": "cuda:0"},
    "audio": {"exclude_prefix": "ZDSR"},
    "mt": {"url": "", "port": 8091, "model": "hy-mt1.5-1.8b", "timeout": 10},
    "speak": {"mode": "zdsr", "zdsr_api": "http://127.0.0.1:26516/api", "channel": 1},
}

# 本地目录名 -> 在线仓库名；models_dir 为空时直接交给上游库下载
MODEL_REFS = {
    "vad": ("iic__speech_fsmn_vad_zh-cn-16k-common-pytorch",
            "iic/speech_fsmn_vad_zh-cn-16k-common-pytorch"),
    "sensevoice": ("iic__SenseVoiceSmall", "iic/SenseVoiceSmall"),
    "qwen_asr": ("Qwen__Qwen3-ASR-1.7B", "Qwen/Qwen3-ASR-1.7B"),
    "tts": ("Qwen3-TTS-12Hz-0.6B-Base",
            "Qwen/Qwen3-TTS-12Hz-0.6B-Base"),
}

SV_LANG = {"en": "English", "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "yue": "Chinese"}
SV_CODE = {"English": "en", "Japanese": "ja", "Korean": "ko", "Chinese": "zh", "Cantonese": "yue"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------- 配置 ----------------
def deep_update(base, extra):
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_update(base[key], value)
        else:
            base[key] = value


def load_config(path):
    cfg = json.loads(json.dumps(DEFAULTS))  # 深拷贝
    path = Path(path).expanduser() if path else ROOT / "config.toml"
    if not path.exists():
        if path.name != "config.toml":
            raise SystemExit(f"配置文件不存在：{path}")
        return cfg
    if tomllib is None:
        raise SystemExit("读取 TOML 配置需要 Python 3.11 或更高版本")
    with open(path, "rb") as f:
        deep_update(cfg, tomllib.load(f))
    log(f"配置：{path}")
    return cfg


def resolve_path(value):
    if not value:
        return None
    p = Path(os.path.expandvars(os.path.expanduser(str(value))))
    return p if p.is_absolute() else (ROOT / p)


def model_ref(name, models_dir):
    local, remote = MODEL_REFS[name]
    if not models_dir:
        return remote
    p = resolve_path(models_dir) / local
    if not p.exists():
        raise FileNotFoundError(
            f"找不到模型目录 {p}；请先运行 python tools/download_models.py，"
            "或把 paths.models_dir 设为空让上游库自动下载")
    return str(p)


# ---------------- 音频来源 ----------------
def loopback_source(q, stop):
    """录默认播放设备的声音（WASAPI 环回），转成 16k 单声道 float32 块。"""
    import pyaudiowpatch as pa
    import numpy as np
    from scipy.signal import resample_poly

    p = pa.PyAudio()
    dev = p.get_default_wasapi_loopback()
    rate, ch = int(dev["defaultSampleRate"]), dev["maxInputChannels"]
    log(f"录音设备：{dev['name']}（{rate}Hz，{ch} 声道）")
    g = gcd(SR, rate)
    up, down = SR // g, rate // g
    st = p.open(format=pa.paFloat32, channels=ch, rate=rate, input=True,
                input_device_index=dev["index"], frames_per_buffer=rate * CHUNK_MS // 1000)
    try:
        while not stop.is_set():
            buf = np.frombuffer(st.read(rate * CHUNK_MS // 1000, exception_on_overflow=False), np.float32)
            mono = buf.reshape(-1, ch).mean(1)
            q.put(resample_poly(mono, up, down).astype(np.float32))
    finally:
        st.close()
        p.terminate()


def find_pid(name):
    out = subprocess.run(["tasklist", "/fo", "csv", "/nh", "/fi", f"imagename eq {name}.exe"],
                         capture_output=True, text=True, encoding="gbk", errors="ignore").stdout
    for line in out.splitlines():
        parts = line.strip('"').split('","')
        if len(parts) > 1 and parts[1].isdigit():
            return int(parts[1])
    return None


def ensure_proccap(cfg):
    """返回 proccap.exe 路径；缺失时用系统自带的 csc 现场编译。"""
    exe = resolve_path(cfg["paths"]["proccap"])
    if exe.exists():
        return exe
    src = ROOT / "native" / "proccap.cs"
    if os.name != "nt" or not src.exists():
        raise SystemExit(f"找不到 {exe}，且无法现场编译（需要 Windows 和 native/proccap.cs）")
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    candidates = [windir / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe",
                  windir / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe"]
    csc = next((c for c in candidates if c.exists()), None)
    if csc is None:
        raise SystemExit("找不到 csc.exe；请安装 .NET Framework 4.x，或按 README 手动编译 proccap")
    log("首次运行：正在编译 proccap.exe……")
    exe.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(csc), "/nologo", "/optimize", "/codepage:65001", "/platform:x64",
                        f"/out:{exe}", str(src)], capture_output=True, text=True, errors="ignore")
    if r.returncode != 0 or not exe.exists():
        raise SystemExit(f"编译 proccap 失败：\n{r.stdout}\n{r.stderr}")
    return exe


def proc_source(cfg, mode, name, q, stop):
    """include：只录名为 name 的程序；exclude：录所有发声程序，跳过名字以 name 开头的。"""
    import numpy as np

    exe = ensure_proccap(cfg)
    if mode == "include":
        pid = find_pid(name)
        if pid is None:
            raise RuntimeError(f"没找到进程 {name}.exe")
        cmd = [str(exe), "include", str(pid)]
        log(f"录音：只录 {name}.exe（PID {pid}）")
    else:
        cmd = [str(exe), "excludename", name, str(os.getpid())]
        log(f"录音：所有程序的声音，排除名字以 {name} 开头的程序")
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    atexit.register(p.kill)
    n = SR * CHUNK_MS // 1000 * 2
    try:
        while not stop.is_set():
            b = p.stdout.read(n)
            if not b:
                raise RuntimeError("proccap 意外退出")
            q.put(np.frombuffer(b, np.int16).astype(np.float32) / 32768)
    finally:
        p.kill()


def file_source(path, q, stop, speed, ffmpeg):
    """测试用：把文件按真实速度（或加速）喂进来，模拟实时。"""
    import numpy as np

    raw = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-ac", "1",
                          "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.float32)
    n = SR * CHUNK_MS // 1000
    log(f"测试文件：{path}（{len(a) / SR:.1f} 秒）")
    t0 = time.time()
    for i in range(0, len(a), n):
        if stop.is_set():
            return
        q.put(a[i:i + n].copy())
        wait = t0 + (i + n) / SR / speed - time.time()
        if wait > 0:
            time.sleep(wait)
    for _ in range(int(2000 / CHUNK_MS)):   # 结尾补 2 秒静音，让最后一句收尾
        q.put(np.zeros(n, np.float32))
    q.put(None)


# ---------------- 翻译 ----------------
class Translator:
    """调用兼容 OpenAI /v1/chat/completions 的服务；本地没有就拉起 llama-server。"""

    def __init__(self, cfg):
        self.cfg = cfg["mt"]
        paths = cfg["paths"]
        self.url = (self.cfg.get("url") or f"http://127.0.0.1:{self.cfg['port']}/v1/chat/completions")
        self.llama = resolve_path(paths.get("llama_server"))
        self.gguf = resolve_path(paths.get("gguf"))
        self.proc = None

    def _up(self):
        base = self.url.split("/v1/")[0]
        try:
            urllib.request.urlopen(f"{base}/health", timeout=1)
            return True
        except Exception:
            return False

    def start(self):
        if self.cfg.get("url") or self._up():
            return
        if not self.llama or not self.llama.exists():
            raise SystemExit("翻译服务没启动，且没有配置 paths.llama_server；"
                             "请修改 config.toml，或设置 mt.url 指向已有服务")
        if not self.gguf or not self.gguf.exists():
            raise SystemExit(f"找不到翻译模型 {self.gguf}；请先下载或修改 paths.gguf")
        log("启动翻译服务 llama-server……")
        port = str(self.cfg["port"])
        p = subprocess.Popen([str(self.llama), "-m", str(self.gguf), "-ngl", "99", "-c", "2048", "-np", "1",
                              "--host", "127.0.0.1", "--port", port],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        for _ in range(120):
            if self._up():
                self.proc = p
                atexit.register(p.kill)
                return
            time.sleep(0.5)
        p.kill()
        raise RuntimeError("翻译服务 60 秒内没起来")

    def translate(self, text, context="", tries=2):
        last = None
        for _ in range(tries):
            try:
                return self._request(text, context)
            except Exception as ex:   # noqa: PERF203
                last = ex
        raise last

    def _request(self, text, context):
        if context:
            prompt = (f"{context}\n参考上面的信息，把下面的文本翻译成中文，"
                      "注意不需要翻译上文，也不要额外解释：\n" + text)
        else:
            prompt = f"把下面的文本翻译成中文，不要额外解释。\n\n{text}"
        body = {"model": self.cfg["model"], "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3, "top_p": 0.6, "max_tokens": 256, "stream": False}
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.cfg["timeout"]) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"].strip()

    def stop(self):
        if self.proc:
            self.proc.kill()
            self.proc = None


# ---------------- 朗读 ----------------
def zdsr_speak(cfg, text, interrupt=False):
    """让争渡读屏的独立通道念出来。返回 0 成功，2 没运行或没授权，9 独立通道没就绪。"""
    from urllib.parse import urlencode

    q = urlencode({"action": "speak", "channel": cfg["speak"]["channel"],
                   "interrupt": int(interrupt), "text": text})
    url = cfg["speak"]["zdsr_api"]
    with urllib.request.urlopen(f"{url}?{q}", timeout=3) as r:
        return int(r.read().decode("utf-8-sig").strip() or -1)


class Recorder:
    """把每句原文和译文写进 runs/<时间>.md；--no-record 时静默丢弃。"""

    def __init__(self, path):
        self.f = None
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(path, "w", encoding="utf-8")
        self.f.write(f"# 同传记录 {datetime.now():%Y-%m-%d %H:%M}\n\n")

    def write(self, s):
        if self.f:
            self.f.write(s)
            self.f.flush()

    def close(self):
        if self.f:
            self.f.close()
            self.f = None


# ---------------- 主流水线 ----------------
class Interp:
    def __init__(self, args, cfg, ui_q):
        self.args, self.cfg, self.ui_q = args, cfg, ui_q
        self.audio_q, self.mt_q = queue.Queue(), queue.Queue()
        self.stop = threading.Event()
        self.buf = None
        self.buf_start = 0      # buf[0] 对应的绝对样本号
        self.total = 0          # 已收到的总样本数
        self.seg_beg = None     # 当前句子开始（绝对样本号）
        self.history = []
        if args.no_record:
            self.rec = Recorder(None)
        else:
            runs = resolve_path(cfg["paths"]["runs_dir"])
            self.rec = Recorder(runs / f"{datetime.now():%Y%m%d_%H%M%S}.md")
        self.lat, self.play_lat, self.rtf, self.dropped = [], [], [], 0
        self.tts_q, self.play_q = queue.Queue(), queue.Queue()
        self.tts = None

    def load(self):
        import numpy as np
        import torch
        from funasr import AutoModel

        cfg = self.cfg
        models_dir = cfg["paths"]["models_dir"]
        device = cfg["asr"]["device"]
        if cfg["paths"].get("cuda_dll_dir"):
            dll_dir = str(resolve_path(cfg["paths"]["cuda_dll_dir"]))
            sys.path.insert(0, dll_dir)
            try:
                import cuda_dlls  # noqa: F401
            except ImportError:
                log("⚠ cuda_dll_dir 里没有 cuda_dlls 模块，跳过")

        log(f"载入 VAD 和识别引擎 {self.args.asr} ……")
        kw = dict(device=device, disable_update=True, disable_pbar=True, log_level="ERROR")
        self.vad = AutoModel(model=model_ref("vad", models_dir),
                             max_end_silence_time=self.args.silence_ms, **kw)
        if self.args.asr == "qwen":
            from qwen_asr import Qwen3ASRModel
            self.asr = Qwen3ASRModel.from_pretrained(
                model_ref("qwen_asr", models_dir), dtype=torch.bfloat16, device_map=device,
                max_inference_batch_size=1, max_new_tokens=256)
        else:
            self.asr = AutoModel(model=model_ref("sensevoice", models_dir), **kw)
        self.buf = np.zeros(0, np.float32)
        self.recognize(np.zeros(SR, np.float32))            # 预热

        self.mt = Translator(cfg)
        self.mt.start()
        self.mt.translate("Hello.")                          # 确认翻译服务在线

        if self.args.speak == "clone":
            from qwen_tts import Qwen3TTSModel
            log("载入 Qwen3-TTS（模仿原声）……")
            self.tts = Qwen3TTSModel.from_pretrained(model_ref("tts", models_dir),
                                                     device_map=device, dtype=torch.bfloat16)
            self.tts.generate_voice_clone(text="你好。", language="Chinese",
                                          ref_audio=(np.random.randn(SR * 2).astype(np.float32) * 0.01, SR),
                                          x_vector_only_mode=True)   # 预热
        if torch.cuda.is_available():
            log(f"就绪。显存占用 {torch.cuda.memory_allocated() / 2**30:.1f} GB（本进程）")
        else:
            log("就绪（CPU 模式，延迟会明显变高）")
        if self.args.speak == "zdsr":
            try:
                rc = zdsr_speak(cfg, "同声传译已启动")
                if rc != 0:
                    log(f"⚠ 读屏朗读接口返回 {rc}（2=没运行或没授权，9=独立通道没就绪）")
            except Exception as ex:   # noqa: BLE001
                log(f"⚠ 读屏朗读接口连接失败：{ex}")

    def clip(self, a, b):
        a, b = max(a, self.buf_start), min(b, self.total)
        return self.buf[a - self.buf_start:b - self.buf_start]

    def recognize(self, audio):
        if self.args.asr == "qwen":
            r = self.asr.transcribe(audio=[(audio, SR)], language=[self.args.lang])[0]
            return r.text.strip(), r.language or ""
        from funasr.utils.postprocess_utils import rich_transcription_postprocess

        raw = self.asr.generate(input=audio, language=SV_CODE.get(self.args.lang, "auto"), use_itn=True)[0]["text"]
        m = re.match(r"<\|(\w+)\|>", raw)
        return rich_transcription_postprocess(raw).strip(), SV_LANG.get(m.group(1) if m else "", "")

    def finalize(self, beg, end, cut_at_wall):
        audio = self.clip(beg - int(PAD * SR), end + int(PAD * SR))
        if len(audio) < 0.3 * SR:
            return
        t = time.time()
        text, lang = self.recognize(audio)
        if not text:
            return
        self.mt_q.put((text, lang, cut_at_wall, end / SR, time.time() - t, audio.copy()))

    def quiet_point(self, lo, hi):
        """在 [lo, hi) 里找最安静的 100ms，作为硬切点。"""
        import numpy as np

        a = self.clip(lo, hi)
        w = SR // 10
        if len(a) < 2 * w:
            return hi
        rms = [np.sqrt(np.mean(a[i:i + w] ** 2)) for i in range(0, len(a) - w, w // 2)]
        return lo + int(np.argmin(rms)) * (w // 2) + w // 2

    def asr_loop(self):
        import numpy as np

        cache, last_partial = {}, 0
        while not self.stop.is_set():
            try:
                chunk = self.audio_q.get(timeout=0.5)
            except queue.Empty:
                continue
            final = chunk is None
            if final:
                chunk = np.zeros(SR * CHUNK_MS // 1000, np.float32)
            self.buf = np.concatenate([self.buf, chunk])
            self.total += len(chunk)
            now = time.time()
            res = self.vad.generate(input=chunk, cache=cache, is_final=final, chunk_size=CHUNK_MS)
            for b, e in (res[0]["value"] if res and res[0]["value"] else []):
                if b >= 0 and self.seg_beg is None:
                    self.seg_beg = int(b * SR / 1000)
                if e >= 0 and self.seg_beg is not None:
                    self.finalize(self.seg_beg, int(e * SR / 1000), now)
                    self.seg_beg = None
            # 太长就硬切
            if self.seg_beg is not None and (self.total - self.seg_beg) > MAX_SEG * SR:
                cut = self.quiet_point(self.total - int(1.5 * SR), self.total)
                self.finalize(self.seg_beg, cut, now)
                self.seg_beg = cut
            # 说话中刷新原文预览
            if (self.args.gui and not self.args.no_gui and self.seg_beg is not None
                    and self.audio_q.qsize() < 3 and now - last_partial > PARTIAL_EVERY
                    and self.total - self.seg_beg > SR and not self.args.no_partial):
                text, _ = self.recognize(self.clip(self.seg_beg, self.total))
                last_partial = now
                self.ui_q.put(("partial", text))
            # 只留最近 30 秒音频
            keep = self.total - 30 * SR
            if keep > self.buf_start:
                self.buf = self.buf[keep - self.buf_start:]
                self.buf_start = keep
            if final:
                break
        self.mt_q.put(None)

    def mt_loop(self):
        while True:
            item = self.mt_q.get()
            if item is None:
                break
            text, lang, wall, t_end, asr_s, src_audio = item
            t = time.time()
            if (lang or "").lower().startswith(("chinese", "zh")):
                # 本来就是中文的不翻也不念（也防止万一录到自己念的译文，形成循环）
                self.rec.write(f"- `{t_end:7.1f}s` [中文，跳过] {text}\n")
                continue
            ctx = "\n".join(self.history[-2:]) if self.args.context else ""
            try:
                zh = self.mt.translate(text, ctx)
            except Exception as ex:   # noqa: BLE001
                zh = f"[翻译失败：{ex}]"
            self.history.append(text)
            delay = time.time() - wall          # 从断句（说完）到字幕出现
            self.lat.append(delay)
            self.ui_q.put(("final", text, zh, lang))
            if self.args.speak == "zdsr" and not zh.startswith("[翻译失败"):
                try:
                    zdsr_speak(self.cfg, zh, self.args.interrupt)
                except Exception as ex:   # noqa: BLE001
                    log(f"⚠ 朗读失败：{ex}")
            if self.args.speak == "clone" and not zh.startswith("[翻译失败"):
                self.tts_q.put((zh, src_audio, wall, t_end))
                while self.tts_q.qsize() > self.args.max_backlog:
                    try:
                        old = self.tts_q.get_nowait()
                        self.dropped += 1
                        self.rec.write(f"  - （积压，跳过：{old[0]}）\n")
                    except queue.Empty:
                        break
            if self.args.verbose:
                log(f"[{lang or '?'}] {text}\n           → {zh}   "
                    f"（识别 {asr_s:.2f}s，翻译 {time.time() - t:.2f}s，说完到出字 {delay:.2f}s）")
            self.rec.write(f"- `{t_end:7.1f}s` [{lang}] {text}\n  - {zh}  *（{delay:.2f}s）*\n")
        if self.args.speak == "clone":
            self.tts_q.put(None)   # 等合成和播放收尾后再结束
        else:
            self.finish()

    def finish(self):
        import numpy as np

        if self.lat:
            s = (f"\n共 {len(self.lat)} 句；说完到出译文：中位数 {np.median(self.lat):.2f}s，"
                 f"最长 {max(self.lat):.2f}s\n")
            if self.play_lat:
                s += (f"模仿原声：说完到开始播放 中位数 {np.median(self.play_lat):.2f}s，"
                      f"最长 {max(self.play_lat):.2f}s；合成速度（合成耗时/语音时长）"
                      f"中位数 {np.median(self.rtf):.2f}；因积压跳过 {self.dropped} 句\n")
            log(s.strip())
            self.rec.write(s)
        self.rec.close()
        if getattr(self, "mt", None):
            self.mt.stop()
        self.ui_q.put(("done",))

    # ---------- 模仿原声：用这句的原声当样本合成中文，再按顺序播放 ----------
    def tts_loop(self):
        import numpy as np

        ref = None
        while True:
            item = self.tts_q.get()
            if item is None:
                self.play_q.put(None)
                break
            zh, audio, wall, t_end = item
            if len(audio) >= 1.5 * SR or ref is None:
                ref = audio      # 太短的句子声纹不准，沿用上一句的样本
            t = time.time()
            try:
                wavs, sr = self.tts.generate_voice_clone(text=zh, language="Chinese", ref_audio=(ref, SR),
                                                         x_vector_only_mode=True, max_new_tokens=600)
            except Exception as ex:   # noqa: BLE001
                log(f"⚠ 合成失败：{ex}")
                continue
            w = wavs[0].astype(np.float32)
            if self.args.tts_speed != 1.0:
                import librosa
                w = librosa.effects.time_stretch(w, rate=self.args.tts_speed)
            self.rtf.append((time.time() - t) / max(len(w) / sr, 0.1))
            self.play_q.put((w, sr, wall, zh))

    def play_loop(self):
        import pyaudiowpatch as pa

        p = pa.PyAudio()
        st, cur = None, None
        while True:
            item = self.play_q.get()
            if item is None:
                break
            w, sr, wall, zh = item
            if sr != cur:
                if st:
                    st.close()
                st = p.open(format=pa.paFloat32, channels=1, rate=sr, output=True)
                cur = sr
            d = time.time() - wall
            self.play_lat.append(d)
            if self.args.verbose:
                log(f"  ▶ 播放（说完后 {d:.1f}s）：{zh}")
            st.write(w.tobytes())
        if st:
            st.close()
        p.terminate()
        self.finish()

    def start(self):
        if self.args.file:
            src = threading.Thread(target=file_source,
                                   args=(self.args.file, self.audio_q, self.stop, self.args.speed,
                                         self.cfg["paths"]["ffmpeg"]))
        elif self.args.app:
            src = threading.Thread(target=proc_source,
                                   args=(self.cfg, "include", self.args.app, self.audio_q, self.stop))
        elif self.args.exclude:
            src = threading.Thread(target=proc_source,
                                   args=(self.cfg, "exclude", self.args.exclude, self.audio_q, self.stop))
        else:
            src = threading.Thread(target=loopback_source, args=(self.audio_q, self.stop))
        ths = [src, threading.Thread(target=self.asr_loop), threading.Thread(target=self.mt_loop)]
        if self.args.speak == "clone":
            ths += [threading.Thread(target=self.tts_loop), threading.Thread(target=self.play_loop)]
        for t in ths:
            t.daemon = True
            t.start()


# ---------------- 字幕窗 ----------------
def run_gui(ui_q, on_close):
    import tkinter as tk

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.85)
    root.configure(bg="black")
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    W, H = int(sw * 0.7), 170
    root.geometry(f"{W}x{H}+{(sw - W) // 2}+{sh - H - 80}")
    size = {"v": 24}
    src = tk.Label(root, fg="#bbbbbb", bg="black", font=("Microsoft YaHei", 13),
                   wraplength=W - 30, justify="center")
    zh = tk.Label(root, fg="white", bg="black", font=("Microsoft YaHei", size["v"], "bold"),
                  wraplength=W - 30, justify="center")
    part = tk.Label(root, fg="#7fbfff", bg="black", font=("Microsoft YaHei", 12), wraplength=W - 30)
    zh.pack(pady=(12, 2))
    src.pack()
    part.pack()
    zh.config(text="同传字幕已就绪，播放外语视频试试")

    drag = {}
    root.bind("<Button-1>", lambda e: drag.update(x=e.x, y=e.y))
    root.bind("<B1-Motion>", lambda e: root.geometry(f"+{e.x_root - drag['x']}+{e.y_root - drag['y']}"))

    def wheel(e):
        size["v"] = max(14, min(48, size["v"] + (2 if e.delta > 0 else -2)))
        zh.config(font=("Microsoft YaHei", size["v"], "bold"))

    root.bind("<MouseWheel>", wheel)

    def close(*_):
        on_close()
        root.destroy()

    root.bind("<Button-3>", close)
    root.bind("<Escape>", close)

    def poll():
        try:
            while True:
                m = ui_q.get_nowait()
                if m[0] == "partial":
                    part.config(text=m[1])
                elif m[0] == "final":
                    zh.config(text=m[2])
                    src.config(text=m[1])
                    part.config(text="")
        except queue.Empty:
            pass
        root.after(80, poll)

    poll()
    root.mainloop()


# ---------------- 入口 ----------------
def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="把电脑正在播放的外语实时翻成中文，用读屏独立通道或字幕窗输出。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--config", help="配置文件（默认 ./config.toml，存在才读）")
    ap.add_argument("--lang", default=None, help="固定源语言，如 English / Japanese / Korean；默认自动识别")
    ap.add_argument("--asr", choices=["qwen", "sensevoice"], default=None,
                    help="识别引擎：sensevoice 轻快（<1GB）；qwen 更准但更吃显存")
    ap.add_argument("--device", default=None, help="推理设备，如 cuda:0 或 cpu")
    ap.add_argument("--app", help="只录这个程序的声音（进程名，不带 .exe），如 P5R、chrome")
    ap.add_argument("--exclude", default=None,
                    help="录全部声音但排除名字以它开头的程序；传空字符串则不排除")
    ap.add_argument("--mt-model", default=None, help="翻译服务里的模型名")
    ap.add_argument("--mt-url", default=None, help="已有的 OpenAI 兼容翻译服务地址（设了就不再启动 llama-server）")
    ap.add_argument("--context", action="store_true", help="翻译时附上前两句作参考（可能串句）")
    ap.add_argument("--silence-ms", type=int, default=None, help="停顿多久算一句结束")
    ap.add_argument("--file", help="测试用：回放音频或视频文件，按真实速度喂给流水线")
    ap.add_argument("--speed", type=float, default=1.0, help="回放文件的倍速")
    ap.add_argument("--speak", choices=["zdsr", "clone", "none"], default=None,
                    help="译文怎么念：zdsr=读屏独立通道；clone=模仿原声（比实时慢）；none=不念")
    ap.add_argument("--max-backlog", type=int, default=None, help="模仿原声时最多积压几句，超了丢最旧的")
    ap.add_argument("--tts-speed", type=float, default=None, help="模仿原声的播放语速倍数")
    ap.add_argument("--interrupt", action="store_true", help="新译文打断还没念完的旧译文")
    ap.add_argument("--gui", action="store_true", help="显示置顶字幕窗")
    ap.add_argument("--no-gui", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-partial", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-record", action="store_true", help="不写 runs 记录")
    ap.add_argument("--verbose", action="store_true", help="打印每一句")
    ap.add_argument("--list-sessions", action="store_true", help="列出当前有声音会话的程序后退出")
    return ap.parse_args(argv)


def build_cfg(args):
    cfg = load_config(args.config)
    if args.asr:
        cfg["asr"]["engine"] = args.asr
    if args.device:
        cfg["asr"]["device"] = args.device
    if args.mt_model:
        cfg["mt"]["model"] = args.mt_model
    if args.mt_url:
        cfg["mt"]["url"] = args.mt_url
    if args.silence_ms is not None:
        cfg.setdefault("asr", {})["silence_ms"] = args.silence_ms
    if args.speak:
        cfg["speak"]["mode"] = args.speak
    if args.max_backlog is not None:
        cfg.setdefault("speak", {})["max_backlog"] = args.max_backlog
    if args.tts_speed is not None:
        cfg.setdefault("speak", {})["tts_speed"] = args.tts_speed
    if args.exclude is None:
        args.exclude = cfg["audio"].get("exclude_prefix", "")
    # 补全派生参数
    args.asr = cfg["asr"]["engine"]
    args.silence_ms = cfg["asr"].get("silence_ms", 500)
    args.speak = cfg["speak"]["mode"]
    args.max_backlog = cfg["speak"].get("max_backlog", 4)
    args.tts_speed = cfg["speak"].get("tts_speed", 1.0)
    return cfg


def main(argv=None):
    args = parse_args(argv)
    cfg = build_cfg(args)

    if args.list_sessions:
        exe = ensure_proccap(cfg)
        return subprocess.call([str(exe), "sessions"])

    if args.file:
        args.verbose = True
        if args.speak == "zdsr":
            args.speak = "none"      # 回放测试默认不出声，避免吵到人
    ui_q = queue.Queue()
    it = Interp(args, cfg, ui_q)
    it.load()
    it.start()
    if args.gui and not args.no_gui:
        run_gui(ui_q, it.stop.set)
    else:
        if not args.file:
            log("同传运行中。关闭这个窗口或按 Ctrl+C 退出。")
        try:
            while True:
                m = ui_q.get()
                if m[0] == "done":
                    break
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
