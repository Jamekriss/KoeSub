@echo off
setlocal
chcp 936 >nul
cd /d "%~dp0"
set "PYW=%~dp0env\Scripts\pythonw.exe"
if not exist "%PYW%" (
    echo [错误] 找不到内置 Python 环境：%PYW%
    echo 请先按 docs\USAGE.md 安装环境，或直接进入「启动器」文件夹使用 BAT。
    pause
    exit /b 1
)
start "" "%PYW%" "%~dp0启动器\KoeSub_GUI.py"
