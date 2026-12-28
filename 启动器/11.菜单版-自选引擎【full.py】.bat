@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 菜单版 自选引擎
REM 菜单：可选TW/v3、语言、格式；自定义里可加 --recall v3 做二合一。
echo   菜单：可选TW/v3、语言、格式；自定义里可加 --recall v3 做二合一。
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
if not exist "%INIT%\full.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
echo.
echo   1  TW 识别 + 分离 + GalTransl（同 01，SRT+ASS）
echo   2  large-v3 快速不分离（同 05）
echo   3  v3 歌曲滑窗（同 06）
echo   4  TW 歌曲（同 06B）
echo   5  自定义（语言 + 格式 + 引擎）
echo   6  二合一（TW主轨 + v3短句补漏，同 01B）
echo ============================================
set "CH=1"
set /p "CH=输入数字后回车（默认 1）: "
set "ARGS=--models tw --asr tw --sep --mo bi --fmt srt --ass"
if "%CH%"=="2" set "ARGS=--models v3 --no-sep --mo bi --fmt srt"
if "%CH%"=="3" set "ARGS=--models v3 --sep --song --mo bi --fmt srt"
if "%CH%"=="4" set "ARGS=--models tw --asr tw --sep --song --mo bi --fmt srt --ass"
if "%CH%"=="5" call :CUSTOM
if "%CH%"=="6" set "ARGS=--models tw --asr tw --sep --mo bi --fmt srt --ass --recall v3"
goto :AFTER11

:CUSTOM
set "ASR=tw"
set /p "ASR=识别引擎 tw / v3（默认 tw）: "
set "MO=bi"
set /p "MO=语言 bi简日双语 / bit繁日双语 / s仅简 / t仅繁 / ja仅日 / all全部（默认 bi）: "
set "FMT=ass"
set "EXTRA="
set /p "FMT=格式 srt / ass / lrc / srt+ass / all（默认 ass）: "
if /i "%FMT%"=="srt+ass" set "EXTRA=--ass"
if /i "%FMT%"=="srt,ass" set "EXTRA=--ass"
if /i "%FMT%"=="srt+ass" set "FMT=srt"
if /i "%FMT%"=="srt,ass" set "FMT=srt"
set "SONG="
set /p "SONG=是歌曲吗 y/N（默认 N）: "
set "ARGS=--models %ASR% --sep --mo %MO% --fmt %FMT% %EXTRA%"
if /i "%ASR%"=="tw" set "ARGS=--models tw --asr tw --sep --mo %MO% --fmt %FMT% %EXTRA%"
if /i "%SONG%"=="y" set "ARGS=%ARGS% --song"
goto :eof
:AFTER11

if "%~1"=="" goto ASK
call :EACH %*
goto DONE

:ASK
echo.
echo   把视频/文件夹拖到本 BAT 上；也可以把路径粘进来回车
set "P="
set /p "P=路径: "
if "%P%"=="" goto DONE
set P=%P:"=%
call :EACH "%P%"
goto DONE

:EACH
if "%~1"=="" goto :eof
if exist "%~1\" goto EACH_DIR
call :ONE "%~1"
goto EACH_NEXT
:EACH_DIR
call :FOLDER "%~1"
:EACH_NEXT
shift
goto :EACH

:FOLDER
echo   扫描文件夹：%~1
for %%E in (mkv mp4 m4v avi mov webm flv wmv ts m2ts m4a wav mp3 flac aac ogg) do for %%V in ("%~1\*.%%E") do call :ONE "%%~V"
goto :eof

:ONE
if exist "%~1" goto ONE_RUN
echo [跳过] 找不到：%~1
goto :eof
:ONE_RUN
echo.
echo --------------------------------------------------
echo   处理：%~nx1
echo --------------------------------------------------
"%PY%" "%INIT%\full.py" "%~1" %ARGS% --flat
if errorlevel 1 goto ONEFAIL
echo [完成] %~nx1
goto :eof
:ONEFAIL
set /a FAIL+=1
echo [失败] %~nx1  （往上翻看报错）
goto :eof

:DONE
echo.
if "%FAIL%"=="0" goto DONE_OK
echo ==== 有 %FAIL% 个失败 ====
goto DONE_END
:DONE_OK
echo ==== 全部完成，字幕在：%OUT% ====
:DONE_END
pause
exit /b 0

:NOPY
echo [ERROR] 找不到 %PY%
echo         请确认 env 文件夹和 BAT 在同一个目录
pause
exit /b 1

:NOINIT
echo [ERROR] 找不到 %INIT%\full.py
echo         请确认 init 文件夹和 BAT 在同一个目录
pause
exit /b 1

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1
