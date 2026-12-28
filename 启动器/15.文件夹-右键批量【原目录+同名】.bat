@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 文件夹 原目录同名
REM 原目录同名：右键文件夹空白处或拖文件夹；先选语言/格式；字幕写在视频旁边，文件名同视频。
echo   原目录同名：右键文件夹空白处或拖文件夹；默认 Cohere 2.0 高速识别+翻译；字幕写在视频旁边，文件名同视频。
REM 语言可多选（13/123），单选无后缀；多选时仅简体无后缀，其他语言保留 .bilingual/.繁/.ja 后缀。
echo   语言可多选（13/123），单选无后缀；多选时仅简体无后缀，其他语言保留 .bilingual/.繁/.ja 后缀。
set "BASE=%~dp0..\"
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
if defined KOESUB_PYTHON if exist "%KOESUB_PYTHON%" set "PY=%KOESUB_PYTHON%"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
if not exist "%PY%" goto NOPY
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto BADENV
if not exist "%INIT%\batch_queue.py" goto NOINIT

set "MO="
set "FMT="
set "DIR="
:PARSE
if "%~1"=="" goto PARSE_DONE
if /i "%~1"=="--mo" goto GET_MO
if /i "%~1"=="--fmt" goto GET_FMT
if "%DIR%"=="" set "DIR=%~1"
shift
goto PARSE
:GET_MO
set "MO=%~2"
shift
shift
goto PARSE
:GET_FMT
set "FMT=%~2"
shift
shift
goto PARSE
:PARSE_DONE

if "%DIR%"=="" (
    echo   把文件夹拖到本 BAT 上，或直接输入路径。
    set /p "DIR=文件夹: "
)
set "DIR=%DIR:"=%"
if not exist "%DIR%" goto NODIR

if "%MO%"=="" call :ASK_MO
if /i "%MO%"=="ask" call :ASK_MO
if "%FMT%"=="" call :ASK_FMT

echo.
echo   文件夹：%DIR%
echo   本次：%MO% / %FMT%
echo   输出：视频所在目录，文件名与视频同名
echo   多选时：仅简体无后缀，其他语言保留 .bilingual / .繁 / .ja 后缀
if "%MO%"=="6" echo   全部语言：等同于 12345
echo.
"%PY%" "%INIT%\batch_queue.py" "%DIR%" --engine cohere --mo %MO% --fmt "%FMT%" --par 2 --models tw --same-dir --flat
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成，字幕已写入视频所在目录 ====)
pause
exit /b 0

:ASK_MO
echo.
echo   语言（可多选）：
echo   1  简日双语
echo   2  繁日双语
echo   3  仅简体
echo   4  仅繁体
echo   5  仅日语
echo   6  全部语言（=12345）
echo ============================================
echo   例：13 = 简日双语 + 仅简体；123 = 简日双语 + 繁日双语 + 仅简体
set "MO=1"
set /p "CH=语言数字（默认 1，可输入 13/123）: "
if not "%CH%"=="" set "MO=%CH%"
goto :eof

:ASK_FMT
echo.
echo   格式：
echo   1  SRT
echo   2  ASS（默认）
echo   3  LRC 歌词
echo   4  SRT + ASS
echo   5  全部格式
echo ============================================
set "FMT=ass"
set /p "F=格式数字（默认 2=ASS）: "
if "%F%"=="1" set "FMT=srt"
if "%F%"=="2" set "FMT=ass"
if "%F%"=="3" set "FMT=lrc"
if "%F%"=="4" set "FMT=srt,ass"
if "%F%"=="5" set "FMT=all"
goto :eof

:NODIR
echo [ERROR] 文件夹不存在：%DIR%
pause
exit /b 1

:NOPY
echo [ERROR] 找不到 %PY%
echo         请确认 env 文件夹和 BAT 在同一目录
pause
exit /b 1

:NOINIT
echo [ERROR] 找不到 %INIT%\batch_queue.py
echo         请确认 init 文件夹和 BAT 在同一目录
pause
exit /b 1

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1
