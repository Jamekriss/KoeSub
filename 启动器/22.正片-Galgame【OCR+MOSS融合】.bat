@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title Galgame融合 OCR+MOSS识别+重叠择优+GalTransl
REM 组合：FlowOCR画面日文文字识别 + MOSS-Transcribe-Diarize-0.9B 精修语音识别 + 文本融合(同一时间段比较画面OCR与MOSS语音谁更完整，取更全者；只有画面字或只有语音的句子都保留) + GalTransl gal37vk(预设11)翻译；不做BS/人声分离/二意见共识。输出简日双语 SRT+ASS。
echo   组合：FlowOCR画面文字 + MOSS精修语音识别 + 融合(重叠比较OCR/语音，取更完整) + GalTransl翻译
echo   说明：galgame/动态漫画专用：无语音的画面旁白由OCR保留；无画面文字的纯语音由MOSS保留；重叠同一句取信息更完整的一边。
echo   输出：最终字幕写到视频同目录 KoeSub AI翻译[百度飞桨PP-OCRv6识别+MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]/[ASS] 下 简体/繁体/简日双语/繁日双语（与视频同名）；视频旁另复制同名简体 .ass；工作/审计报告写到「字幕输出」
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
echo   引擎：FlowOCR + MOSS精修 + 融合择优 + GalTransl(gal37vk/预设11)
echo --------------------------------------------------
"%PY%" "%INIT%\galgame_combo.py" "%~1" --backend moss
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
