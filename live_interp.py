#!/usr/bin/env python3
"""Windows 本地实时同传：按进程捕获系统音频 → 本地识别与中文翻译 → 读屏独立通道朗读或置顶字幕窗。

配置见 config.example.toml，命令行参数优先；运行 --help 查看全部选项。
"""
from __future__ import annotations

import argparse
import atexit
import ctypes
import http.client
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from math import gcd
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

__version__ = "0.2.3"

ROOT = Path(__file__).resolve().parent
SR = 16000              # 全链路统一 16k 单声道
CHUNK_MS = 200          # VAD 每次吃 200ms
MAX_SEG = 7.5           # 一句最长 7.5 秒，超了在最安静处硬切
PAD = 0.22              # 句子前后各多留 0.22 秒，保护起音与轻柔词尾
PARTIAL_EVERY = 1.0     # 说话中每 1 秒刷新一次原文预览
MIN_RMS = 0.006         # 低能量纯噪声门限
MIN_PEAK = 0.03
PENDING_WAIT_WEAK_S = 0.70    # 弱停顿（逗号、接续助词、短片无标点）软等待合并时间
PENDING_WAIT_REJECT_S = 1.05  # 强未完结（格助词、起手词、英语介/冠词、超短片）软等待合并时间
RESET_IDLE_S = 12.0     # 超过 12 秒无语音自动重置锁定语种和翻译上文
MT_KEEPALIVE_IDLE_S = 3.0  # Keep-Alive 空闲超 3 秒主动重建连接，防止服务端回收导致超时堵车

NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

DEFAULTS = {
    "paths": {
        "models_dir": "models",  # 相对仓库根；空 = 交给上游库自动下载
        "proccap": "native/proccap.exe",
        "ffmpeg": "ffmpeg",      # 在 PATH 里就写 ffmpeg，否则写完整路径
        "transcribe_lib": "",    # 可选：transcribe.dll 路径（未装 native wheel 时填）
        "asr_gguf": "models/Qwen3-ASR-1.7B-Q8_0.gguf",
        "llama_server": "",
        "gguf": "models/Hy-MT3-1.8B-Q8_0.gguf",
        "cuda_dll_dir": "",
        "runs_dir": "runs",
    },
    "asr": {
        "engine": "transcribe-cpp",
        "backend": "vulkan",     # transcribe-cpp 后端：auto / vulkan / cuda / cpu
        "device": "cuda:0",      # funasr / PyTorch 设备
        "silence_ms": 550,
        "smart_chunk": True,
    },
    "audio": {"exclude_prefix": "ZDSR"},
    "mt": {
        "url": "",
        "port": 8092,
        "model": "hy-mt3-1.8b",
        "timeout": 2.5,
        "context": True,
        "context_lines": 3,
    },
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
LANG_ALIASES = {
    "zh": "Chinese", "chinese": "Chinese", "yue": "Chinese", "cantonese": "Chinese",
    "ja": "Japanese", "jpn": "Japanese", "japanese": "Japanese",
    "en": "English", "eng": "English", "english": "English",
    "ko": "Korean", "kor": "Korean", "korean": "Korean",
    "fr": "French", "french": "French", "de": "German", "german": "German",
    "es": "Spanish", "spanish": "Spanish", "ru": "Russian", "russian": "Russian",
    "it": "Italian", "italian": "Italian", "pt": "Portuguese", "portuguese": "Portuguese",
}
LANG_TO_ISO = {
    "Chinese": "zh", "Japanese": "ja", "English": "en", "Korean": "ko",
    "French": "fr", "German": "de", "Spanish": "es", "Russian": "ru",
    "Italian": "it", "Portuguese": "pt",
}

RE_KANA = re.compile(r"[\u3040-\u30ff]")
RE_HANGUL = re.compile(r"[\uac00-\ud7af]")
RE_CJK = re.compile(r"[\u4e00-\u9fff]")
RE_MEANINGFUL = re.compile(r"[A-Za-z0-9\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")
RE_SENT_END = re.compile(r"[。！？!?\.]$")
JA_INCOMPLETE_TAIL = set("はがをにのでともへや、,")
JA_INCOMPLETE_SUFFIX = ("けど", "から", "って", "ので", "のに", "ながら", "けれど", "て", "で", "し")
JA_REJECT_STARTERS = {
    "あの", "この", "その", "いや", "まあ", "ちょっと", "もし", "それで",
    "えっと", "なんか", "でも", "じゃあ", "では", "つまり",
}
JA_STRONG_END_SUFFIX = (
    "ます", "ました", "ません", "です", "でした", "ない", "た", "だ",
    "よ", "ね", "か", "な", "わ", "ぞ", "ぜ",
)
EN_INCOMPLETE_WORDS = {
    "and", "but", "or", "so", "that", "which", "who", "because", "if", "when", "while",
    "to", "of", "in", "on", "at", "for", "with", "from", "by", "about", "as",
    "the", "a", "an", "is", "are", "was", "were", "will", "would", "can", "could", "have", "has",
}
EN_STRICT_INCOMPLETE_WORDS = {"and", "but", "or", "because", "if", "when", "while", "the", "a", "an", "of"}
EN_FILLER_STARTERS = {"well", "um", "uh"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------- Windows 进程组回收 ----------------
class WinJobObject:
    """Windows 进程组（KILL_ON_JOB_CLOSE）：父进程无论如何退出，内核自动结束子进程以释放显存。"""

    def __init__(self):
        self._handle = None
        if os.name != "nt":
            return
        try:
            import ctypes.wintypes as w

            k32 = ctypes.windll.kernel32
            k32.CreateJobObjectW.restype = w.HANDLE
            k32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
            k32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
            k32.CloseHandle.argtypes = [w.HANDLE]

            class BASIC(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", w.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", w.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", w.DWORD),
                    ("SchedulingClass", w.DWORD),
                ]

            class IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
                )]

            class EXT(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", BASIC),
                    ("IoInfo", IO),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            h = k32.CreateJobObjectW(None, None)
            if not h:
                return
            info = EXT()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if k32.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)):
                self._handle = h
            else:
                k32.CloseHandle(h)
        except Exception:
            self._handle = None

    def assign(self, proc):
        if self._handle and proc is not None:
            try:
                ctypes.windll.kernel32.AssignProcessToJobObject(self._handle, int(proc._handle))
            except Exception:
                pass


_JOB = WinJobObject()


# ---------------- 语种防抖与断句辅助 ----------------
def norm_lang(lang: str | None) -> str:
    if not lang:
        return ""
    k = lang.strip().lower()
    return LANG_ALIASES.get(k, lang.strip().capitalize())


def classify_ending(text: str, lang: str, duration_s: float = 2.0) -> str:
    """多语种三态句尾判停：strong=立即输出，weak=短等待合并，reject=长等待合并。"""
    t = text.strip()
    if not t or duration_s >= 4.5:
        return "strong"
    if t.endswith(("？", "?", "！", "!")):
        return "strong"
    if t.endswith((",", "，", "、", ";", "；", ":", "：")):
        return "weak"
    if lang == "Japanese" or RE_KANA.search(t):
        core = t.rstrip("。、,.")
        if not core:
            return "strong"
        if core in JA_REJECT_STARTERS or core[-1] in JA_INCOMPLETE_TAIL:
            return "reject"
        if any(core.endswith(s) for s in JA_INCOMPLETE_SUFFIX):
            return "weak"
        if any(core.endswith(s) for s in JA_STRONG_END_SUFFIX):
            return "strong"
        return "reject" if duration_s < 1.2 else "strong"
    if lang == "English":
        words = re.findall(r"[A-Za-z']+", t.rstrip(". ").lower())
        if len(words) == 1 and words[0] in EN_FILLER_STARTERS:
            return "reject"
        if RE_SENT_END.search(t):
            if words and words[-1] in EN_STRICT_INCOMPLETE_WORDS:
                return "reject"
            return "strong"
        if words and words[-1] in EN_INCOMPLETE_WORDS:
            return "reject"
        return "weak" if duration_s < 1.2 else "strong"
    if RE_SENT_END.search(t):
        return "strong"
    return "weak" if duration_s < 1.3 else "strong"


def looks_incomplete(text: str, lang: str, duration_s: float = 2.0) -> bool:
    return classify_ending(text, lang, duration_s) != "strong"


def is_low_energy_noise(audio) -> bool:
    """过滤极弱底噪和过短瞬态噪声，避免纯噪声段触发 ASR 幻觉。"""
    import numpy as np

    if len(audio) < int(0.40 * SR):
        return True
    rms = float(np.sqrt(np.mean(audio ** 2)))
    peak = float(np.max(np.abs(audio)))
    return rms < MIN_RMS or peak < MIN_PEAK


def is_junk_text(text: str) -> bool:
    """过滤纯标点、纯空格、孤立单英文字母/数字及孤立单假名碎片。"""
    t = text.strip()
    if not t:
        return True
    chars = RE_MEANINGFUL.findall(t)
    if not chars:
        return True
    if len(chars) == 1 and (re.fullmatch(r"[A-Za-z0-9]", chars[0]) or RE_KANA.fullmatch(chars[0])):
        return True
    return False


class LanguageHysteresis:
    """多语种自动识别防抖动滞回状态机。"""

    def __init__(self, fixed_lang: str | None = None):
        self.fixed_lang = norm_lang(fixed_lang) if fixed_lang else None
        self.active_lang: str | None = self.fixed_lang
        self.zh_streak = 0
        self.other_lang: str | None = None
        self.other_streak = 0
        self.last_wall = 0.0

    def maybe_reset_on_idle(self, now: float) -> bool:
        if self.fixed_lang:
            return False
        if self.last_wall and (now - self.last_wall) > RESET_IDLE_S:
            self.active_lang = None
            self.zh_streak = 0
            self.other_lang = None
            self.other_streak = 0
            return True
        return False

    def decide(self, raw_lang: str, text: str, duration_s: float, now: float):
        """返回 (resolved_lang, should_skip_chinese, need_recheck_lang)。"""
        self.last_wall = now
        if self.fixed_lang:
            return self.fixed_lang, self.fixed_lang == "Chinese", None

        lang = norm_lang(raw_lang)
        if RE_KANA.search(text):
            lang = "Japanese"
        elif RE_HANGUL.search(text):
            lang = "Korean"

        if self.active_lang and self.active_lang != "Chinese":
            if lang == self.active_lang:
                self.zh_streak = 0
                self.other_streak = 0
                return lang, False, None
            if lang == "Chinese" or not lang:
                cjk_n = len(RE_CJK.findall(text))
                if duration_s < 1.5:
                    return self.active_lang, False, self.active_lang
                self.zh_streak += 1
                if (duration_s >= 2.5 and cjk_n >= 6) or self.zh_streak >= 2:
                    self.active_lang = "Chinese"
                    self.zh_streak = 0
                    self.other_streak = 0
                    return "Chinese", True, None
                return self.active_lang, False, self.active_lang
            if duration_s < 1.3:
                return self.active_lang, False, None
            if lang == self.other_lang:
                self.other_streak += 1
            else:
                self.other_lang = lang
                self.other_streak = 1
            if duration_s >= 2.2 or self.other_streak >= 2:
                self.active_lang = lang
                self.zh_streak = 0
                self.other_streak = 0
            return lang, False, None

        if lang == "Chinese":
            self.zh_streak += 1
            self.other_streak = 0
            if duration_s >= 1.5 or self.zh_streak >= 2:
                self.active_lang = "Chinese"
            return "Chinese", True, None

        if lang:
            self.zh_streak = 0
            if lang == self.other_lang:
                self.other_streak += 1
            else:
                self.other_lang = lang
                self.other_streak = 1
            if duration_s >= 1.5 or self.other_streak >= 2:
                self.active_lang = lang
                self.other_streak = 0
            return lang, False, None

        return "", False, None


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
    import numpy as np
    import pyaudiowpatch as pa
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
    windir = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot", ""))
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
    _JOB.assign(p)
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


# ---------------- 翻译（Keep-Alive 持久连接 + Hy-MT3 防串句上下文） ----------------
class Translator:
    """调用兼容 OpenAI /v1/chat/completions 的服务；本地没有就拉起 llama-server。"""

    def __init__(self, cfg):
        self.cfg = cfg["mt"]
        self.device = cfg.get("asr", {}).get("device", "cuda:0")
        paths = cfg["paths"]
        self.url = self.cfg.get("url") or f"http://127.0.0.1:{self.cfg['port']}/v1/chat/completions"
        self.parsed = urllib.parse.urlparse(self.url)
        self.use_keepalive = self.parsed.scheme == "http" and self.parsed.hostname in ("127.0.0.1", "localhost")
        self.llama = resolve_path(paths.get("llama_server"))
        self.gguf = resolve_path(paths.get("gguf"))
        self.proc = None
        self._conn = None
        self._last_ok = 0.0
        self._lock = threading.Lock()

    def _up(self):
        base = self.url.split("/v1/")[0]
        try:
            return NOPROXY.open(f"{base}/health", timeout=1).status == 200
        except Exception:
            return False

    def start(self):
        if self.cfg.get("url"):
            return
        if self._up():
            log(f"复用已有翻译服务 {self.url}")
            return
        if not self.llama or not self.llama.exists():
            raise SystemExit("翻译服务没启动，且没有配置 paths.llama_server；"
                             "请修改 config.toml，或设置 mt.url 指向已有服务")
        if not self.gguf or not self.gguf.exists():
            raise SystemExit(f"找不到翻译模型 {self.gguf}；请先下载或修改 paths.gguf")
        log(f"启动翻译服务 llama-server（{self.gguf.name}）……")
        port = str(self.cfg["port"])
        ngl = "0" if str(self.device).lower() == "cpu" else "99"
        p = subprocess.Popen(
            [str(self.llama), "-m", str(self.gguf), "-ngl", ngl, "-c", "2048", "-np", "1",
             "--host", "127.0.0.1", "--port", port, "--no-webui"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000,
        )
        _JOB.assign(p)
        for _ in range(120):
            if self._up():
                self.proc = p
                atexit.register(p.kill)
                return
            if p.poll() is not None:
                raise RuntimeError("翻译服务进程意外退出")
            time.sleep(0.25)
        p.kill()
        raise RuntimeError("翻译服务 30 秒内没起来")

    def _reset_conn(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def translate(self, text: str, ctx_lines: list[str] | None = None, tries: int = 3) -> str:
        last = None
        for i in range(tries):
            try:
                return self._request(text, ctx_lines or [])
            except Exception as ex:   # noqa: PERF203
                self._reset_conn()
                last = ex
                if i < tries - 1:
                    time.sleep(0.05)
        raise last

    def _request(self, text: str, ctx_lines: list[str]) -> str:
        if ctx_lines:
            bg = "\n".join(ctx_lines)
            prompt = (
                f"【背景信息】\n{bg}\n\n"
                f"请结合背景信息将以下文本翻译为中文。注意不需要翻译【背景信息】，只输出【待翻译文本】的译文。\n\n"
                f"【待翻译文本】\n{text}"
            )
        else:
            prompt = f"将以下文本翻译为中文，注意只需要输出翻译后的结果，不要额外解释：\n\n{text}"
        max_tok = max(48, min(160, int(len(text) * 2.5)))
        body = {
            "model": self.cfg["model"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "top_p": 0.6,
            "repeat_penalty": 1.05,
            "max_tokens": max_tok,
            "stop": ["\n\n", "【"],
            "stream": False,
        }
        payload = json.dumps(body).encode("utf-8")
        if self.use_keepalive:
            with self._lock:
                if self._conn is not None and (time.monotonic() - self._last_ok) > MT_KEEPALIVE_IDLE_S:
                    self._reset_conn()
                if self._conn is None:
                    host = self.parsed.hostname or "127.0.0.1"
                    port = self.parsed.port or int(self.cfg["port"])
                    self._conn = http.client.HTTPConnection(host, port, timeout=self.cfg["timeout"])
                path = self.parsed.path or "/v1/chat/completions"
                self._conn.request("POST", path, body=payload,
                                   headers={"Content-Type": "application/json", "Connection": "keep-alive"})
                resp = self._conn.getresponse()
                raw = resp.read()
                if resp.status != 200:
                    raise RuntimeError(f"HTTP {resp.status}: {raw[:120]!r}")
                self._last_ok = time.monotonic()
                out = json.loads(raw)["choices"][0]["message"]["content"].strip()
        else:
            req = urllib.request.Request(self.url, payload, {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.cfg["timeout"]) as r:
                out = json.loads(r.read())["choices"][0]["message"]["content"].strip()
        out = out.split("【")[0].strip()
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        return " ".join(lines)

    def stop(self):
        with self._lock:
            self._reset_conn()
        if self.proc:
            self.proc.kill()
            self.proc = None


# ---------------- 朗读 ----------------
def zdsr_speak(cfg, text, interrupt=False):
    """让争渡读屏的独立通道念出来。返回 0 成功，2 没运行或没授权，9 独立通道没就绪。"""
    q = urllib.parse.urlencode({"action": "speak", "channel": cfg["speak"]["channel"],
                                "interrupt": int(interrupt), "text": text})
    url = cfg["speak"]["zdsr_api"]
    with NOPROXY.open(f"{url}?{q}", timeout=3) as r:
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
        self.history: list[str] = []
        self.lang_state = LanguageHysteresis(args.lang)
        self.tcpp_model = None
        self.tcpp_session = None
        self.tcpp_lang_map: dict[str, str] = {}
        self.pending = None     # (audio, beg, end, text, lang, wall, asr_s, expire_at)
        if args.no_record:
            self.rec = Recorder(None)
        else:
            runs = resolve_path(cfg["paths"]["runs_dir"])
            self.rec = Recorder(runs / f"{datetime.now():%Y%m%d_%H%M%S}.md")
        self.lat, self.play_lat, self.rtf, self.dropped = [], [], [], 0
        self.tts_q, self.play_q = queue.Queue(), queue.Queue()
        self.tts = None

    def _resolve_tcpp_lang(self, lang_name: str | None) -> str | None:
        if not lang_name:
            return None
        n = norm_lang(lang_name)
        if n in self.tcpp_lang_map:
            return self.tcpp_lang_map[n]
        iso = LANG_TO_ISO.get(n)
        if iso and iso in self.tcpp_lang_map:
            return self.tcpp_lang_map[iso]
        return None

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

        engine = self.args.asr
        asr_gguf = resolve_path(cfg["paths"].get("asr_gguf"))
        tcpp_lib = resolve_path(cfg["paths"].get("transcribe_lib"))
        if engine == "transcribe-cpp":
            if tcpp_lib:
                if not tcpp_lib.exists():
                    raise SystemExit(f"找不到配置的 paths.transcribe_lib：{tcpp_lib}")
                os.environ.setdefault("TRANSCRIBE_LIBRARY", str(tcpp_lib))
            if not asr_gguf or not asr_gguf.exists():
                raise SystemExit(
                    f"找不到 GGUF 识别模型 {asr_gguf}；请先运行 python tools/download_models.py，"
                    "或改用 --asr sensevoice / --asr qwen")

        log(f"载入 VAD 和识别引擎 {engine} ……")
        kw = dict(device=device, disable_update=True, disable_pbar=True, log_level="ERROR")
        self.vad = AutoModel(model=model_ref("vad", models_dir),
                             max_end_silence_time=self.args.silence_ms, **kw)
        if engine == "transcribe-cpp":
            import transcribe_cpp as tc

            self.tc = tc
            backend = cfg["asr"].get("backend", "vulkan")
            self.tcpp_model = tc.Model(str(asr_gguf), backend=backend)
            self.tcpp_session = self.tcpp_model.session()
            caps = self.tcpp_model.capabilities
            for code in caps.languages:
                self.tcpp_lang_map[code.lower()] = code
                self.tcpp_lang_map[norm_lang(code)] = code
            log(f"transcribe.cpp 已加载：{self.tcpp_model.arch}/{self.tcpp_model.variant}，"
                f"后端={self.tcpp_model.backend}，支持 {len(caps.languages)} 语种")
        elif engine == "qwen":
            from qwen_asr import Qwen3ASRModel

            self.asr = Qwen3ASRModel.from_pretrained(
                model_ref("qwen_asr", models_dir), dtype=torch.bfloat16, device_map=device,
                max_inference_batch_size=1, max_new_tokens=256)
        else:
            self.asr = AutoModel(model=model_ref("sensevoice", models_dir), **kw)

        self.buf = np.zeros(0, np.float32)
        # 预热：3 秒微弱信号让 Vulkan 启动时提前编完着色器，避免首句卡顿
        warm_len = SR * 3 if engine == "transcribe-cpp" else SR
        warm = (np.sin(np.linspace(0, 120, warm_len)) * 0.001).astype(np.float32)
        try:
            self.recognize(warm, force_lang=self.args.lang)
        except Exception:
            pass

        self.mt = Translator(cfg)
        self.mt.start()
        self.mt.translate("Hello.")

        if self.args.speak == "clone":
            from qwen_tts import Qwen3TTSModel

            log("载入 Qwen3-TTS（模仿原声）……")
            self.tts = Qwen3TTSModel.from_pretrained(model_ref("tts", models_dir),
                                                     device_map=device, dtype=torch.bfloat16)
            self.tts.generate_voice_clone(text="你好。", language="Chinese",
                                          ref_audio=(np.random.randn(SR * 2).astype(np.float32) * 0.01, SR),
                                          x_vector_only_mode=True)
        log(f"就绪（版本={__version__}，引擎={engine}，上下文={'开' if self.args.context else '关'}）。")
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

    def recognize(self, audio, force_lang: str | None = None):
        import numpy as np

        pcm = np.ascontiguousarray(audio, dtype=np.float32)
        if self.args.asr == "transcribe-cpp":
            lang_arg = self._resolve_tcpp_lang(force_lang)
            try:
                res = self.tcpp_session.run(pcm, language=lang_arg, timestamps="none")
            except (self.tc.OutputRepetition, self.tc.OutputTruncated) as exc:
                res = exc.partial_result
            if res is None:
                return "", ""
            return res.text.strip(), norm_lang(res.language or force_lang or "")

        if self.args.asr == "qwen":
            lang_arg = norm_lang(force_lang) if force_lang else None
            r = self.asr.transcribe(audio=[(pcm, SR)], language=[lang_arg])[0]
            return r.text.strip(), norm_lang(r.language or "")

        from funasr.utils.postprocess_utils import rich_transcription_postprocess

        code = SV_CODE.get(norm_lang(force_lang), "auto") if force_lang else "auto"
        raw = self.asr.generate(input=pcm, language=code, use_itn=True)[0]["text"]
        m = re.match(r"<\|(\w+)\|>", raw)
        return rich_transcription_postprocess(raw).strip(), SV_LANG.get(m.group(1) if m else "", "")

    def _emit_segment(self, audio, end_sample, text, lang, cut_at_wall, asr_s):
        if is_junk_text(text):
            return
        dur = len(audio) / SR
        now = time.time()
        reset_ctx = self.lang_state.maybe_reset_on_idle(now)
        resolved_lang, skip_zh, recheck_lang = self.lang_state.decide(lang, text, dur, now)
        if recheck_lang and self.args.asr == "transcribe-cpp":
            t2 = time.time()
            text2, _ = self.recognize(audio, force_lang=recheck_lang)
            asr_s += time.time() - t2
            if text2 and not is_junk_text(text2):
                text = text2
                resolved_lang = recheck_lang
                skip_zh = False
        self.mt_q.put((text, resolved_lang, skip_zh, reset_ctx, cut_at_wall, end_sample / SR, asr_s, audio.copy()))

    def _flush_pending(self):
        if self.pending is None:
            return
        audio, _beg, end, text, lang, wall, asr_s, _exp = self.pending
        self.pending = None
        self._emit_segment(audio, end, text, lang, wall, asr_s)

    def finalize(self, beg, end, cut_at_wall, force_flush=False):
        core = self.clip(beg, end)
        if is_low_energy_noise(core):
            return
        audio = self.clip(beg - int(PAD * SR), end + int(PAD * SR))

        if self.pending is not None:
            _p_audio, p_beg, _p_end, _p_text, _p_lang, _p_wall, _p_asr, _p_exp = self.pending
            if (end - p_beg) / SR <= MAX_SEG:
                self.pending = None
                beg = p_beg
                audio = self.clip(beg - int(PAD * SR), end + int(PAD * SR))
            else:
                self._flush_pending()

        t = time.time()
        text, lang = self.recognize(audio, force_lang=self.args.lang)
        asr_s = time.time() - t
        if is_junk_text(text):
            return

        dur_s = (end - beg) / SR
        end_state = classify_ending(text, lang, dur_s)
        can_hold = (
            not force_flush
            and self.args.smart_chunk
            and self.args.asr in ("transcribe-cpp", "sensevoice")
            and dur_s < 4.5
            and end_state != "strong"
        )
        if can_hold:
            wait_s = PENDING_WAIT_REJECT_S if end_state == "reject" else PENDING_WAIT_WEAK_S
            self.pending = (audio, beg, end, text, lang, cut_at_wall, asr_s, time.time() + wait_s)
            return

        self._emit_segment(audio, end, text, lang, cut_at_wall, asr_s)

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
            if self.pending is not None and time.time() >= self.pending[7] and self.seg_beg is None:
                self._flush_pending()
            try:
                chunk = self.audio_q.get(timeout=0.15)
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
                    self.finalize(self.seg_beg, int(e * SR / 1000), now, force_flush=final)
                    self.seg_beg = None
            if self.seg_beg is not None and (self.total - self.seg_beg) > MAX_SEG * SR:
                cut = self.quiet_point(self.total - int(1.5 * SR), self.total)
                self.finalize(self.seg_beg, cut, now, force_flush=True)
                self.seg_beg = cut
            if (self.args.gui and not self.args.no_gui and self.seg_beg is not None
                    and self.audio_q.qsize() < 3 and now - last_partial > PARTIAL_EVERY
                    and self.total - self.seg_beg > SR and not self.args.no_partial):
                text, _ = self.recognize(self.clip(self.seg_beg, self.total), force_lang=self.args.lang)
                last_partial = now
                self.ui_q.put(("partial", text))
            keep = self.total - 30 * SR
            if keep > self.buf_start:
                self.buf = self.buf[keep - self.buf_start:]
                self.buf_start = keep
            if final:
                self._flush_pending()
                break
        self.mt_q.put(None)

    def mt_loop(self):
        while True:
            item = self.mt_q.get()
            if item is None:
                break
            text, lang, skip_zh, reset_ctx, wall, t_end, asr_s, src_audio = item
            if reset_ctx:
                self.history.clear()
            t = time.time()
            if skip_zh:
                self.rec.write(f"- `{t_end:7.1f}s` [中文，跳过] {text}\n")
                continue
            ctx = self.history[-self.args.context_lines:] if self.args.context else []
            try:
                zh = self.mt.translate(text, ctx)
            except Exception as ex:   # noqa: BLE001
                zh = f"[翻译失败：{ex}]"
            if zh and not zh.startswith("[翻译失败"):
                self.history.append(f"{text} -> {zh}")
                if len(self.history) > 12:
                    self.history = self.history[-12:]
            delay = time.time() - wall
            self.lat.append(delay)
            self.ui_q.put(("final", text, zh, lang))
            if self.args.speak == "zdsr" and zh and not zh.startswith("[翻译失败"):
                try:
                    zdsr_speak(self.cfg, zh, self.args.interrupt)
                except Exception as ex:   # noqa: BLE001
                    log(f"⚠ 朗读失败：{ex}")
            if self.args.speak == "clone" and zh and not zh.startswith("[翻译失败"):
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
            self.rec.write(f"- `{t_end:7.1f}s` [{lang or '?'}] {text}\n  - {zh}  *（识别 {asr_s:.2f}s，总 {delay:.2f}s）*\n")
        if self.args.speak == "clone":
            self.tts_q.put(None)
        else:
            self.finish()

    def finish(self):
        if getattr(self, "_finished", False):
            return
        self._finished = True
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
        if self.tcpp_session:
            self.tcpp_session.close()
            self.tcpp_session = None
        if self.tcpp_model:
            self.tcpp_model.close()
            self.tcpp_model = None
        if getattr(self, "mt", None):
            self.mt.stop()
        self.ui_q.put(("done",))

    # ---------- 模仿原声 ----------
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
                ref = audio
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
    zh.config(text="同传字幕已就绪，播放外语音频即可开始")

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
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--config", help="配置文件（默认 ./config.toml，存在才读）")
    ap.add_argument("--lang", default=None, help="固定源语言，如 English / Japanese / Korean；默认自动识别（带防抖）")
    ap.add_argument("--asr", choices=["transcribe-cpp", "qwen", "sensevoice"], default=None,
                    help="识别引擎：transcribe-cpp（默认，GGUF 加速）；qwen（PyTorch）；sensevoice（轻量极速）")
    ap.add_argument("--asr-backend", choices=["auto", "vulkan", "cuda", "cpu"], default=None,
                    help="transcribe-cpp 计算后端")
    ap.add_argument("--device", default=None, help="VAD / PyTorch 推理设备，如 cuda:0 或 cpu")
    ap.add_argument("--app", help="只录指定程序的声音（进程名，不带 .exe），如 chrome")
    ap.add_argument("--exclude", default=None,
                    help="录全部声音但排除名字以它开头的程序；传空字符串则不排除")
    ap.add_argument("--mt-model", default=None, help="翻译服务里的模型名")
    ap.add_argument("--mt-url", default=None, help="已有的 OpenAI 兼容翻译服务地址（设了就不再启动 llama-server）")
    ap.add_argument("--context", dest="context", action="store_true", default=None, help="开启上下文翻译")
    ap.add_argument("--no-context", dest="context", action="store_false", help="关闭上下文翻译")
    ap.add_argument("--context-lines", type=int, default=None, help="上下文参考句数")
    ap.add_argument("--silence-ms", type=int, default=None, help="停顿多久算一句结束")
    ap.add_argument("--no-smart-chunk", action="store_true", help="关闭句尾未完结助词软等待合并")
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
    if args.asr_backend:
        cfg["asr"]["backend"] = args.asr_backend
    if args.device:
        cfg["asr"]["device"] = args.device
    if args.mt_model:
        cfg["mt"]["model"] = args.mt_model
    if args.mt_url:
        cfg["mt"]["url"] = args.mt_url
    if args.context is not None:
        cfg["mt"]["context"] = args.context
    if args.context_lines is not None:
        cfg["mt"]["context_lines"] = args.context_lines
    if args.silence_ms is not None:
        cfg.setdefault("asr", {})["silence_ms"] = args.silence_ms
    if args.no_smart_chunk:
        cfg.setdefault("asr", {})["smart_chunk"] = False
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
    args.silence_ms = cfg["asr"].get("silence_ms", 550)
    args.smart_chunk = bool(cfg["asr"].get("smart_chunk", True))
    args.context = bool(cfg["mt"].get("context", True))
    args.context_lines = int(cfg["mt"].get("context_lines", 3))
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
            args.speak = "none"      # 回放测试默认不出声
    ui_q = queue.Queue()
    it = Interp(args, cfg, ui_q)
    it.load()
    it.start()
    try:
        if args.gui and not args.no_gui:
            run_gui(ui_q, it.stop.set)
        else:
            if not args.file:
                log("同传运行中。关闭这个窗口或按 Ctrl+C 退出。")
            while True:
                m = ui_q.get()
                if m[0] == "done":
                    break
    except KeyboardInterrupt:
        pass
    finally:
        it.stop.set()
        it.finish()
    return 0


if __name__ == "__main__":
    sys.exit(main())
