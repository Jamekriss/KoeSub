@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 936 >nul
title 旧版 sub.py
REM 旧版入口：兼容老片/老参数，功能比01少。
echo   旧版入口：兼容老片/老参数，功能比01少。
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
if "%~1"=="" (echo 把视频拖到本 BAT 上 & pause & exit /b 1)
echo.
echo   旧版 sub.py：%~nx1
"%PY%" "%INIT%\sub.py" "%~1" --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成，字幕在：%OUT% ====)
pause
exit /b 0
