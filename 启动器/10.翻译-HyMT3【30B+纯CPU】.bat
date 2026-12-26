@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 936 >nul
title HyMT3 翻译
REM HyMT3翻译：只翻日文srt，不识别；30B纯CPU很慢。
echo   HyMT3翻译：只翻日文srt，不识别；30B纯CPU很慢。
set "BASE=%~dp0.."
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
set "OUT=%BASE%字幕输出"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
set "FAIL=0"
if not exist "%PY%" goto NOPY
if not exist "%INIT%\hymt_tr.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
if "%~1"=="" (echo 把一个日文 .srt 拖到本 BAT 上 & pause & exit /b 1)
set "PRESET=11"
set /p "PRESET=翻译预设 1=忠实 4=歌词 11=主编（默认 11）: "
if "%PRESET%"=="" set "PRESET=11"
echo.
echo   翻译：%~nx1   预设：%PRESET%
"%PY%" "%INIT%\hymt_tr.py" "%~1" %PRESET% --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成 ====)
pause
exit /b 0
