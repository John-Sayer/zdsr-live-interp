#!/usr/bin/env python3
"""构建面向普通用户的干净压缩包（支持中文版与英文版）。

压缩包第一层只放用户直接操作的入口，其余程序文件全部收入 app/ 子目录：
  - 中文版（--lang zh）：01_首次安装.cmd、02_启动同传.cmd、使用说明.md、app/
  - 英文版（--lang en）：01_setup.cmd、02_start.cmd、README.md、app/

用法：
  python tools/build_release_zip.py --lang zh --out dist/zdsr-live-interp-win-zh.zip
  python tools/build_release_zip.py --lang en --out dist/zdsr-live-interp-win-en.zip
"""
import argparse
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXCLUDE_NAMES = {
    ".git",
    ".github",
    ".gitattributes",
    ".gitignore",
    ".public-repo",
    ".venv",
    "__pycache__",
    "vendor",
    "models",
    "runs",
    "dist",
    "config.toml",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
}
EXCLUDE_REL = {
    "tools/check_repo.py",
    "tools/build_release_zip.py",
    "native/proccap.exe",
}

INSTALL_CMD = (
    "@echo off\r\n"
    "chcp 65001 >nul\r\n"
    "call \"%~dp0app\\setup.cmd\" %*\r\n"
)

START_CMD = (
    "@echo off\r\n"
    "chcp 65001 >nul\r\n"
    "call \"%~dp0app\\start.cmd\" %*\r\n"
)

USER_GUIDE_ZH = """# 争渡实时同传（Windows 本地版）

## 首次使用（三步完成）

1. 将整个压缩包完整解压到本地文件夹（不要在压缩软件里直接双击）。
2. 双击本目录里的 `01_首次安装.cmd`。
   - 如果 Windows 弹出「Windows 已保护你的电脑」，点击或按 Tab 找到「更多信息」回车，再选择「仍要运行」。
   - 脚本会自动在 `app/` 内准备便携版 Python 3.12（不改动系统环境变量）、检测显卡并安装所需组件，最后在桌面生成「争渡实时同传」快捷方式。
   - 最后一步会列出需要下载的第三方 AI 模型与许可协议，确认后输入 `y` 并回车开始下载。
3. 安装完成后，双击本目录的 `02_启动同传.cmd`（或桌面上的「争渡实时同传」快捷方式）即可开始同声传译。

## 常用方式

- 仅显示字幕、不连接争渡读屏：在命令行运行 `02_启动同传.cmd --speak none --gui`。
- 只翻译指定软件的声音（例如浏览器）：运行 `02_启动同传.cmd --app chrome --gui`。
- 完整说明、硬件要求、常见问题与第三方许可见 `app/README.md`、`app/docs/` 与 `app/NOTICE`。
"""

USER_GUIDE_EN = """# ZDSR Live Interpreter (Windows Local Edition)

## First-Time Setup (3 Steps)

1. Extract the entire ZIP archive to a local folder (do not run scripts directly inside the ZIP viewer).
2. Double-click `01_setup.cmd` in this folder.
   - If Windows SmartScreen shows "Windows protected your PC", choose **More info** -> **Run anyway**.
   - The script sets up a self-contained portable Python 3.12 inside `app/` (without changing system `PATH`), detects GPU VRAM to select the proper profile, installs dependencies, and creates a desktop shortcut.
   - In the final step, review the third-party model licenses and enter `y` to download the weights.
3. After setup completes, double-click `02_start.cmd` (or the desktop shortcut) to start live interpretation.

## Common Options

- Subtitles only (without ZDSR): run `02_start.cmd --speak none --gui`.
- Capture a single application (e.g. Chrome): run `02_start.cmd --app chrome --gui`.
- Full documentation and third-party license notices are located in `app/README.en.md`, `app/docs/`, and `app/NOTICE`.
"""

LANG_LAYOUT = {
    "zh": ("01_首次安装.cmd", "02_启动同传.cmd", "使用说明.md", USER_GUIDE_ZH),
    "en": ("01_setup.cmd", "02_start.cmd", "README.md", USER_GUIDE_EN),
}


def should_skip(rel_posix: str, name: str) -> bool:
    if name in EXCLUDE_NAMES or name.endswith(".local.txt") or name.endswith(".pyc"):
        return True
    if rel_posix in EXCLUDE_REL:
        return True
    return False


def stage_release(stage_root: Path, lang: str) -> None:
    if stage_root.exists():
        shutil.rmtree(stage_root)
    app_dir = stage_root / "app"
    app_dir.mkdir(parents=True, exist_ok=True)

    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = Path(dirpath).relative_to(ROOT)
        kept_dirs = []
        for d in dirnames:
            rel_d = (rel_dir / d).as_posix()
            if not should_skip(rel_d, d):
                kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in filenames:
            rel_f = (rel_dir / fname).as_posix()
            if should_skip(rel_f, fname):
                continue
            src = Path(dirpath) / fname
            dst = app_dir / rel_dir / fname
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    install_name, start_name, guide_name, guide_text = LANG_LAYOUT[lang]
    (stage_root / install_name).write_bytes(INSTALL_CMD.encode("utf-8"))
    (stage_root / start_name).write_bytes(START_CMD.encode("utf-8"))
    (stage_root / guide_name).write_text(guide_text, encoding="utf-8", newline="\r\n")


def pack_zip(stage_root: Path, out_zip: Path) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        out_zip.unlink()
    top_name = stage_root.name
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dirpath, _dirnames, filenames in os.walk(stage_root):
            for fname in sorted(filenames):
                full = Path(dirpath) / fname
                arc = (Path(top_name) / full.relative_to(stage_root)).as_posix()
                zf.write(full, arc)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="构建第一层精简的用户版 ZIP 压缩包")
    ap.add_argument("--lang", choices=["zh", "en"], default="zh", help="外层入口语言（zh 或 en）")
    ap.add_argument(
        "--out",
        default="",
        help="输出 ZIP 路径（默认 dist/zdsr-live-interp-win-<lang>.zip）",
    )
    ap.add_argument(
        "--dir-name",
        default="zdsr-live-interp",
        help="压缩包内顶层文件夹名称",
    )
    ap.add_argument(
        "--keep-dir",
        action="store_true",
        help="在输出 ZIP 同级保留解压后的文件夹便于直接体验",
    )
    args = ap.parse_args()

    out_path = args.out or str(ROOT / "dist" / f"zdsr-live-interp-win-{args.lang}.zip")
    out_zip = Path(out_path).resolve()
    stage_root = out_zip.parent / args.dir_name
    stage_release(stage_root, args.lang)
    pack_zip(stage_root, out_zip)
    if not args.keep_dir:
        shutil.rmtree(stage_root)

    print(f"已生成压缩包（{args.lang}）：{out_zip} ({out_zip.stat().st_size} bytes)")
    if args.keep_dir:
        print(f"已保留文件夹：{stage_root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
