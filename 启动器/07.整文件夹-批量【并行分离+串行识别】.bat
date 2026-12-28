@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 整文件夹批量
REM 批量：整文件夹，语言/格式同04；识别同01，短句漏法同01。
echo   批量：整文件夹，语言/格式同04；识别同01，短句漏法同01。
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
if not exist "%INIT%\batch_queue.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
echo.
echo   整文件夹批量：先并行分离人声，再串行识别翻译
echo ============================================
echo   语言（可多选）：
echo   1  简日双语
echo   2  繁日双语
echo   3  仅简体
echo   4  仅繁体
echo   5  仅日语
echo   6  全部语言（=12345）
echo   例：13 = 简日双语 + 仅简体；123 = 简日双语 + 繁日双语 + 仅简体
echo ============================================
set "MO=1"
set /p "CH=语言数字（默认 1，可输入 13/123）: "
if not "%CH%"=="" set "MO=%CH%"
echo.
echo   格式：1 SRT  2 ASS  3 LRC  4 SRT+ASS  5 全部
set "FMT=ass"
set /p "F=格式数字（默认 2=ASS）: "
if "%F%"=="1" set "FMT=srt"
if "%F%"=="2" set "FMT=ass"
if "%F%"=="3" set "FMT=lrc"
if "%F%"=="4" set "FMT=srt,ass"
if "%F%"=="5" set "FMT=all"
set "PAR=2"
set /p "PAR=同时分离几个（默认 2，16G 内存建议 2）: "
if "%PAR%"=="" set "PAR=2"
set "DIR="
if not "%~1"=="" set "DIR=%~1"
if "%DIR%"=="" set /p "DIR=把文件夹拖进来或粘路径: "
set DIR=%DIR:"=%
if exist "%DIR%\" goto DIR_OK
echo [ERROR] 文件夹不存在：%DIR%
pause
exit /b 1
:DIR_OK
echo.
echo   文件夹：%DIR%
echo   输出档：%MO%   并行：%PAR%
echo.
"%PY%" "%INIT%\batch_queue.py" "%DIR%" --mo %MO% --fmt "%FMT%" --par %PAR% --models tw --same-dir --flat
if errorlevel 1 (echo. & echo [失败] 批量中断，往上翻报错) else (echo. & echo ==== 全部完成，字幕在：%OUT% ====)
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
