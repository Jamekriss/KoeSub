@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 正片 自选输出
REM 自选：先选语言再选格式，默认ASS。识别同01，短句漏法同01；要补短句用01B。
echo   自选：先选语言再选格式，默认ASS。识别同01，短句漏法同01；要补短句用01B。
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
echo   格式：
echo   1  SRT
echo   2  ASS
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
echo   本次：%MO% / %FMT%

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
"%PY%" "%INIT%\full.py" "%~1" --models tw --asr tw --sep --mo %MO% --fmt "%FMT%" --flat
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
