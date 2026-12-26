@echo off
setlocal
chcp 936 >nul
cd /d "%~dp0"
set "PYW=%~dp0env\Scripts\pythonw.exe"
if exist "%PYW%" (
    start "" "%PYW%" "%~dp0启动器\KoeSub_GUI.py"
    exit /b 0
)
if exist "%~dp0KoeSub.exe" (
    start "" "%~dp0KoeSub.exe"
    exit /b 0
)
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0启动器\KoeSub_GUI.py"
    exit /b 0
)
echo [KoeSub] 未找到可选 Python 环境，也没有 KoeSub.exe。
echo 请先按 docs\USAGE.md 安装环境，或直接进入「启动器」文件夹使用 BAT。
pause
exit /b 1
