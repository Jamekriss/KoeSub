@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 歌词强制对齐
REM 歌词对齐：已有歌词txt，强制对齐时间轴；不做ASR，不会补词。
echo   歌词对齐：已有歌词txt，强制对齐时间轴；不做ASR，不会补词。
set "BASE=%~dp0..\"
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
if defined KOESUB_PYTHON if exist "%KOESUB_PYTHON%" set "PY=%KOESUB_PYTHON%"
set "OUT=%BASE%字幕输出"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
set "FAIL=0"
if not exist "%PY%" goto NOPY
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto BADENV
if not exist "%INIT%\lyrics_align.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
set "MEDIA="
if not "%~1"=="" set "MEDIA=%~1"
if "%MEDIA%"=="" set /p "MEDIA=把视频/音频拖进来后回车: "
for %%I in ("%MEDIA%") do set "MEDIA=%%~I"
if exist "%MEDIA%" goto MEDIA_OK
echo [ERROR] 文件不存在：%MEDIA%
pause
exit /b 1
:MEDIA_OK
set "LYR="
if not "%~2"=="" set "LYR=%~2"
if "%LYR%"=="" set /p "LYR=把歌词 txt 拖进来后回车: "
for %%I in ("%LYR%") do set "LYR=%%~I"
if exist "%LYR%" goto LYR_OK
echo [ERROR] 歌词不存在：%LYR%
pause
exit /b 1
:LYR_OK
echo.
echo   媒体：%MEDIA%
echo   歌词：%LYR%
echo.
"%PY%" "%INIT%\lyrics_align.py" "%MEDIA%" "%LYR%" --sep --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成，字幕在：%OUT% ====)
pause
exit /b 0

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1

:NOPY
echo [ERROR] 找不到 %PY%
echo         请确认 env 在项目根目录；若未安装，请在本机运行 scripts\setup_env.bat 重建
pause
exit /b 1
