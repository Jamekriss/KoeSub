@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 936 >nul
title 旧版歌曲
REM 旧版歌曲：v3滑窗，兼容用；新歌优先06/06B。
echo   旧版歌曲：v3滑窗，兼容用；新歌优先06/06B。
set "BASE=%~dp0.."
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
set "OUT=%BASE%字幕输出"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
set "FAIL=0"
if not exist "%PY%" goto NOPY
if not exist "%INIT%\song.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
if "%~1"=="" (echo 把歌曲/视频拖到本 BAT 上 & pause & exit /b 1)
echo.
echo   旧版歌曲识别：%~nx1
"%PY%" "%INIT%\song.py" "%~1"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成（字幕已写入 字幕输出）====)
pause
exit /b 0
