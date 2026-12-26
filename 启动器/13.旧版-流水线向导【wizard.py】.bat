@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 936 >nul
title 旧版向导
REM 旧版向导：交互式选模型/预设，兼容用。
echo   旧版向导：交互式选模型/预设，兼容用。
set "BASE=%~dp0.."
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
set "OUT=%BASE%字幕输出"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
set "FAIL=0"
if not exist "%PY%" goto NOPY
if not exist "%INIT%\wizard.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
if "%~1"=="" (echo 把视频拖到本 BAT 上 & pause & exit /b 1)
"%PY%" "%INIT%\wizard.py" "%~1"
pause
exit /b 0
