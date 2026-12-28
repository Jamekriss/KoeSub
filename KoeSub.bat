@echo off
setlocal
chcp 936 >nul
cd /d "%~dp0"
set "PYW=%~dp0env\Scripts\pythonw.exe"
set "PYC=%~dp0env\Scripts\python.exe"
if defined KOESUB_PYTHON (
    if exist "%KOESUB_PYTHON%" (
        for %%I in ("%KOESUB_PYTHON%") do set "PYW=%%~dpIpythonw.exe"
        if not exist "%PYW%" set "PYW=%KOESUB_PYTHON%"
        goto LAUNCH
    )
)
if exist "%PYC%" (
    "%PYC%" -c "import sys" >nul 2>nul
    if errorlevel 1 goto BADENV
    goto LAUNCH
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

:BADENV
echo [KoeSub] Python 环境已损坏，无法启动：%PYC%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1

:LAUNCH
start "" "%PYW%" "%~dp0启动器\KoeSub_GUI.py"
exit /b 0
