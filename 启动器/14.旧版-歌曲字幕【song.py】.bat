@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 旧版歌曲
REM 旧版歌曲：v3滑窗，兼容用；新歌优先06/06B。
echo   旧版歌曲：v3滑窗，兼容用；新歌优先06/06B。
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
if not exist "%INIT%\song.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
if "%~1"=="" (echo 把歌曲/视频拖到本 BAT 上 & pause & exit /b 1)
echo.
echo   旧版歌曲识别：%~nx1
"%PY%" "%INIT%\song.py" "%~1"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成（字幕已写入 字幕输出）====)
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
