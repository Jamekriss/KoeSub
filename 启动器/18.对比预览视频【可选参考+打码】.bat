@echo off
setlocal EnableExtensions
chcp 936 >nul
call "%~dp0_时间戳选项.bat"
cd /d "%~dp0.."
title 对比预览视频 参考字幕组 vs 本流水线
REM 独立入口：对已生成字幕的视频制作对比预览（可选参考字幕/打码/起始时间）。
set "BASE=%~dp0..\"
set "INIT=%~dp0..\init"
set "PY=%BASE%env\Scripts\python.exe"
if defined KOESUB_PYTHON if exist "%KOESUB_PYTHON%" set "PY=%KOESUB_PYTHON%"
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
if not exist "%PY%" goto NOPY
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto BADENV
if not exist "%INIT%\compare_video.py" goto NOINIT

set "VIDEO=%~1"
if "%VIDEO%"=="" (
    echo   把视频拖到本 BAT 上，或直接输入视频路径。
    set /p "VIDEO=视频路径: "
)
set "VIDEO=%VIDEO:"=%"
if not exist "%VIDEO%" goto NOVIDEO

echo.
echo ============================================
echo   KoeSub 对比预览视频（左参考 / 右本流水线）
echo   视频: %VIDEO%
echo ============================================
echo.
set "START=0"
set /p "START=从第几秒开始 [默认 0]： "
if not defined START set "START=0"
set "DUR=90"
set /p "DUR=预览多少秒 [默认 90]： "
if not defined DUR set "DUR=90"

echo.
echo   打码（字幕与左上角标签保持清晰；薄码/厚码/不打码）:
echo     1  不打码
echo     2  薄码（默认，轻度模糊）
echo     3  厚码（重度模糊，只看字幕）
set "MASK=2"
set /p "MASKCH=请选择 [1-3，回车=2]： "
if not defined MASKCH set "MASKCH=2"
set "MASKCH=%MASKCH: =%"
if "%MASKCH%"=="1" set "MASK=none"
if "%MASKCH%"=="2" set "MASK=light"
if "%MASKCH%"=="3" set "MASK=heavy"
if not defined MASK goto BADMASK

echo.
echo   参考字幕（可选）:
echo     直接回车 = 自动找视频同目录 参考*.ass；找不到就只做单画面
echo     输入 none = 强制单画面（不需要参考字幕）
echo     输入其他 = 参考字幕 ASS 路径
set "REF="
set /p "REF=参考字幕 [回车=自动 / none=无参考]： "
if defined REF set "REF=%REF:"=%"

echo.
echo ============================================
echo   起始: %START% 秒   时长: %DUR% 秒   打码: %MASK%
if "%REF%"=="" echo   参考: 自动查找同目录 参考*.ass
if /i "%REF%"=="none" echo   参考: 无（单画面）
if not "%REF%"=="" if /i not "%REF%"=="none" echo   参考: %REF%
echo ============================================
echo.
if "%REF%"=="" (
    "%PY%" -X utf8 "%INIT%\compare_video.py" "%VIDEO%" --start %START% --duration %DUR% --mask %MASK%
) else (
    "%PY%" -X utf8 "%INIT%\compare_video.py" "%VIDEO%" --ref "%REF%" --start %START% --duration %DUR% --mask %MASK%
)
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [ERROR] 生成失败，退出码 %RC%。请把上面的报错发给我。
) else (
    echo [OK] 对比预览已生成，默认在视频同目录的 对比预览 文件夹。
)
pause
exit /b %RC%

:BADMASK
echo [ERROR] 打码选项无效
pause
exit /b 1
:NOVIDEO
echo [ERROR] 视频不存在: %VIDEO%
pause
exit /b 1
:NOPY
echo [ERROR] 找不到 %PY%
pause
exit /b 1
:NOINIT
echo [ERROR] 找不到 %INIT%\compare_video.py
pause
exit /b 1

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1
