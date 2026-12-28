@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 韩语转中文：可选识别模型+翻译模型
set "BASE=%~dp0..\"
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
if defined KOESUB_PYTHON if exist "%KOESUB_PYTHON%" set "PY=%KOESUB_PYTHON%"
set "OUT=%BASE%字幕输出"
if not exist "%PY%" goto NOPY
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto BADENV
if not exist "%INIT%\full_korean.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1

if "%~1"=="" goto ASK
set "P=%~1"
goto MENU
:ASK
echo.
echo   请把韩语视频/文件夹拖到本 BAT 上，或粘贴路径后回车：
set "P="
set /p "P=路径: "
if "%P%"=="" goto END
set "P=%P:"=%"
:MENU
echo.
echo ==================================================
echo   韩语转中文（识别模型 + 翻译模型可选）
echo ==================================================
echo   识别模型（测试：Whisper turbo / large-v3 对 4 句韩语 CER 0）：
echo     1. Whisper large-v3-turbo（默认，CER 0，最快）
echo     2. Whisper large-v3（质量优先）
echo     3. MOSS 0.9B（韩语备选）
echo     4. Cohere 2.0 / C2（韩语）
echo     5. Cohere 2.0 Nano（极速）
set "ASR=turbo"
set "C="
set /p "C=请选择 [1-5，回车=1]: "
if "%C%"=="2" set "ASR=v3"
if "%C%"=="3" set "ASR=moss"
if "%C%"=="4" set "ASR=c2"
if "%C%"=="5" set "ASR=c2nano"

echo.
echo   翻译模型（韩译中）：
echo     1. Sakura-Galtransl-7B-v3.7（默认，歌词最自然）
echo     2. GalTransl-v4-4B（最快）
echo     3. Hy-MT3-7B（多语专用）
echo     4. Hy-MT3-30B（质量高但慢）
echo     5. Qwen3-VL-8B（通用多语）
echo     6. GalTransl-7B-v2.6
set "MT=gal37vk"
set "M="
set /p "M=请选择 [1-6，回车=1]: "
if "%M%"=="2" set "MT=gal4vk"
if "%M%"=="3" set "MT=hymt7"
if "%M%"=="4" set "MT=hymt"
if "%M%"=="5" set "MT=qwen3vl8bvk"
if "%M%"=="6" set "MT=galvk"

echo.
echo   开始：识别=%ASR%  翻译=%MT%
echo   输出目录：%OUT%
"%PY%" -X utf8 "%INIT%\full_korean.py" "%P%" --asr %ASR% --mt %MT% --same-dir --flat
if errorlevel 1 goto FAIL
echo.
echo [完成] 字幕已输出到：%OUT%
goto END

:NOPY
echo [ERROR] 找不到 Python 环境：%PY%
goto END
:NOINIT
echo [ERROR] 找不到脚本：%INIT%\full_korean.py
goto END
:FAIL
echo.
echo [失败] 韩语转中文未完成，请查看上方日志。
:END
pause
exit /b 0

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1
