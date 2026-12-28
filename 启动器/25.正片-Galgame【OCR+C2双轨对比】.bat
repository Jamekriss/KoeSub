@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title Galgame双轨对比 OCR+C2识别(不互补)+GalTransl
REM 组合：FlowOCR画面日文文字识别 + C2(Cohere-Transcribe-2.0)语音识别；不做互补择优/不丢弃任何一边，双轨同时保留合并为一个ASS：最多4行——顶部ASR语音识别日文/中文，底部OCR画面文字日文/中文（OCR 中文沿用原样式 Default1 粉色）；超过30字自动换行；GalTransl gal37vk(预设11)分别翻译；不做BS/人声分离/二意见共识。
echo   组合：FlowOCR画面文字 + C2(Cohere2.0)语音识别 + 双轨合并(不互补、同时保留) + GalTransl翻译
echo   样式：顶部ASR日文/中文（日文在上、中文在下）；底部OCR日文/中文（OCR 中文沿用原 Default1 粉色，贴最底；超过30字自动换行）
echo   说明：OCR与语音各走各的识别/翻译，不做重叠择优、不丢弃任何一边；ASR在顶部、OCR在底部，同一时间轴双轨并存，方便直接对比。
echo   输出：双轨 ASS（简体/繁体）写入「KoeSub AI翻译[百度飞桨PP-OCRv6识别+ASR识别+翻译][ASS]」；纯语音 SRT 与双语 ASS 写入「KoeSub AI翻译[ASR识别+翻译]」；视频旁复制同名简体 .ass（双轨版）；工作/审计写到「字幕输出」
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
if not exist "%INIT%\galgame_combo.py" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1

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
for /R "%~1" %%V in (*.mp4 *.mkv *.m4v *.avi *.mov *.webm *.flv *.wmv *.ts *.m2ts) do call :ONE "%%~fV"
goto :eof

:ONE
if exist "%~1" goto ONE_RUN
echo [跳过] 找不到：%~1
goto :eof
:ONE_RUN
echo.
echo --------------------------------------------------
echo   处理：%~nx1
echo   引擎：FlowOCR + C2(Cohere2.0)语音识别 + 双轨(顶部ASR / 底部OCR粉色) + GalTransl(gal37vk/预设11)
echo --------------------------------------------------
"%PY%" "%INIT%\galgame_combo.py" "%~1" --backend cohere --mode dual --linebreak 30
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
echo ==== 全部完成：最终字幕在视频目录 KoeSub AI翻译[模型链][SRT]/[ASS] 分类文件夹；视频旁有同名简体 .ass ====
:DONE_END
pause
exit /b 0

:NOPY
echo [ERROR] 找不到 %PY%
echo         请确认 env 文件夹和 BAT 在同一个目录
pause
exit /b 1

:NOINIT
echo [ERROR] 找不到 %INIT%\galgame_combo.py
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
