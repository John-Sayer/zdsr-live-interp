@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo 尚未完成首次安装，请先双击运行首次安装脚本（01_首次安装.cmd 或 setup.cmd）。
    echo.
    pause
    exit /b 1
)
if not exist "config.toml" (
    echo 找不到 config.toml，请先双击运行首次安装脚本（01_首次安装.cmd 或 setup.cmd）。
    echo.
    pause
    exit /b 1
)
if "%~1"=="" (
    ".venv\Scripts\python.exe" live_interp.py --gui
) else (
    ".venv\Scripts\python.exe" live_interp.py %*
)
echo.
pause
