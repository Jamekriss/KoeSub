@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 屏幕字 galgame OCR+翻译
REM 画面上的文字（galgame 对话框、气泡、提示框），不靠音轨。
REM 识别内核 FlowOCR（PP-OCRv6 ONNX），运行时在 init\flowocr_runtime。
REM 2026-12-18：支持整个文件夹（递归子目录，整季/OVAs 一次跑完）；默认翻译统一为 gal37vk（与右键菜单一致）；
REM            复用重译也可选模型；每次运行自动记到 运行记录\。
set "BASE=%~dp0..\"
set "PY=%BASE%env\Scripts\python.exe"
if defined KOESUB_PYTHON if exist "%KOESUB_PYTHON%" set "PY=%KOESUB_PYTHON%"
set "SCRIPT=%BASE%init\flow_ocr.py"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
if not exist "%PY%" goto NOPY
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto BADENV
if not exist "%SCRIPT%" goto NOSCRIPT

set "IN=%~1"
if "%IN%"=="" goto ASK
if not exist "%IN%" goto NOFILE
goto ASKOPT

:ASK
echo.
echo   把 galgame 视频 或 装着视频的文件夹 拖到本 BAT 上（文件夹会递归子目录，整季一次跑完）
echo   也可粘贴完整路径后回车
echo.
set "IN="
set /p "IN=路径: "
if "%IN%"=="" goto END
set IN=%IN:"=%
if not exist "%IN%" goto NOFILE

:ASKOPT
echo.
echo   时间窗口（都填 0 = 从第 0 秒跑到片尾，推荐）
echo   只跑某一段就填秒数，例如从 90 秒起跑 3 分钟：起点 90、时长 180
set "ST=0"
set /p "ST=从第几秒开始（回车=0）: "
if "%ST%"=="" set "ST=0"
set "DUR=0"
set /p "DUR=总共跑多少秒（回车=0 全片）: "
if "%DUR%"=="" set "DUR=0"
echo.
echo   1. GPU 识别 + 翻译（默认，出 日文SRT + 中文SRT + 双语ASS）
echo   2. GPU 只识别日文（不翻译，快）
echo   3. CPU 识别 + 翻译（占资源，慢一些）
echo   4. 复用上次识别结果，只重跑翻译（对比模型时用）
set "M=1"
set /p "M=选择（回车=1）: "
if "%M%"=="" set "M=1"
set "ARGS=--start %ST% --duration %DUR%"
if "%M%"=="2" set "ARGS=%ARGS% --no-translate"
if "%M%"=="3" set "ARGS=%ARGS% --device cpu"
if "%M%"=="4" set "ARGS=%ARGS% --reuse"

if "%M%"=="2" goto RUN

echo.
echo   画面类型
echo     1. 对话/字幕型 galgame（默认，字幕按出现时间一条条出）
echo     2. 整页型 / 静态说明页（漫画气泡、说明书，一页一条按读序）
set "SC=1"
set /p "SC=画面类型（回车=1）: "
if "%SC%"=="" set "SC=1"
if "%SC%"=="2" set "ARGS=%ARGS% --mode page"

echo.
echo   翻译模型（选项后括号是模型代号）
echo     1. Sakura-Galtransl 7B v3.7 极速版【gal37vk】（默认，与右键菜单/正片一致）
echo     2. GalTransl 7B v2.6 极速版【galvk】（旧默认）
echo     3. GalTransl v4 4B 极速版【gal4vk】（最省资源）
echo     4. Hy-MT3 7B【hymt7】（一般，较快）
echo     5. Hy-MT3 30B【hymt】（最准，12GB 显存，约20秒/句）
echo     6. 选多个对比：输入代号逗号隔开，如 galvk,gal37vk,hymt7
echo     7. 四款全跑对比【gal37vk,galvk,gal4vk,hymt7】（不含30B，避免太慢）
set "MT=1"
set /p "MT=翻译模型（回车=1）: "
if "%MT%"=="" set "MT=1"
if "%MT%"=="1" set "MTK=gal37vk"
if "%MT%"=="2" set "MTK=galvk"
if "%MT%"=="3" set "MTK=gal4vk"
if "%MT%"=="4" set "MTK=hymt7"
if "%MT%"=="5" set "MTK=hymt"
if "%MT%"=="7" set "MTK=all"
if "%MT%"=="6" (
  echo   输入要对比的代号，逗号隔开（gal37vk/galvk/gal4vk/hymt7/hymt）：
  set "MTK="
  set /p "MTK=代号: "
)
if not defined MTK set "MTK=gal37vk"
set "ARGS=%ARGS% --mt %MTK%"

:RUN
echo.
echo --------------------------------------------------
echo   素材：%IN%
echo   窗口：%ST%s 起，共 %DUR%s（0/0 = 全片）
if defined MTK echo   翻译：%MTK%
echo   纠错：同目录 ^<片名^>.ocr_fix.tsv 若有则自动应用
echo   日志：运行记录\时间_屏幕字_片名\run.txt / run.log
echo --------------------------------------------------
"%PY%" -X utf8 "%SCRIPT%" "%IN%" %ARGS%
if errorlevel 1 goto FAIL

echo.
echo ==== 完成：字幕在 视频同目录\屏幕字\片名 ====
echo   .ja.srt 日文 / .zh.srt 中文 / .双语.ass（可直接挂播放器）/ -时轴核验.txt
set "OUTOPEN="
if exist "%IN%\" (
  set "OUTOPEN=%IN%\屏幕字"
) else (
  for %%A in ("%IN%") do set "OUTOPEN=%%~dpA屏幕字"
)
if defined OUTOPEN if exist "%OUTOPEN%" start "" explorer "%OUTOPEN%"
goto END

:FAIL
echo.
echo ==== 失败：看上面日志，或 运行记录 里本次 run.log ====

:NOFILE
echo [错误] 找不到文件：%IN%
pause
exit /b 1

:END
echo.
pause
exit /b 0

:NOPY
echo [ERROR] 找不到 %PY%
echo         确认 env 文件夹和 BAT 在同一级目录
pause
exit /b 1

:NOSCRIPT
echo [ERROR] 找不到 %SCRIPT%
echo         确认 init\flow_ocr.py 存在
pause
exit /b 1

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1
