@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 936 >nul
title 字幕回填
REM 回填：人工翻译好的 tsv 转中文srt；不做识别。
echo   回填：人工翻译好的 tsv 转中文srt；不做识别。
set "BASE=%~dp0.."
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
set "OUT=%BASE%字幕输出"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
set "FAIL=0"
if not exist "%PY%" goto NOPY
if not exist "%INIT%\sub.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
if "%~1"=="" (echo 把一个 *.translate.tsv 拖到本 BAT 上 & pause & exit /b 1)
echo.
echo   回填：%~nx1
"%PY%" "%INIT%\sub.py" --backfill "%~1" --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成 ====)
pause
exit /b 0
