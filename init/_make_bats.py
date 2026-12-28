# -*- coding: utf-8 -*-
"""生成 启动器 目录的全部 BAT（GBK / cp936），统一拖拽入口、统一输出到 字幕输出。
项目根目录 = BAT 所在目录的上一级（%~dp0..）。
"""
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HEAD = r'''@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 936 >nul
title {title}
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
if not exist "%INIT%\{script}" goto NOINIT
if not exist "%OUT%" md "%OUT%" >nul 2>&1
'''

TAIL = r'''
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
"%PY%" "%INIT%\{script}" "%~1" {args} --outdir "%OUT%"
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
echo         请确认 BAT 位于项目的 启动器 子目录、env 在项目根目录
echo         若 env 尚未安装，请在本机运行 scripts\setup_env.bat 重建（虚拟环境不能跨电脑拷贝）
pause
exit /b 1

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1

:NOINIT
echo [ERROR] 找不到 %INIT%\{script}
echo         请确认 BAT 位于项目的 启动器 子目录、init 在项目根目录
pause
exit /b 1
'''

BATS = {
    "01.正片-日简双语【TW识别+GalTransl】.bat": (
        "正片 日简双语", "full.py",
        "--models tw --asr tw --sep --mo bi --ass",
        "精准优先：TW识别+人声分离，人名/表记最稳。\n短句、轻声、气声可能漏；要补短句用 01B 或 05。"),
    "01B.正片-二合一【TW精准+v3短句补漏】.bat": (
        "正片 二合一", "full.py",
        "--models tw --asr tw --sep --mo bi --ass --recall v3",
        "二合一：TW主轨保证人名/表记；v3原混音只补TW没覆盖的短句。\n召回比01高，但比01慢，补漏句仍可能误听，建议扫一眼 .recall.txt。"),
    "02.正片-纯简体【TW识别+GalTransl】.bat": (
        "正片 纯简体", "full.py",
        "--models tw --asr tw --sep --mo s",
        "只出简体：识别/分离同01，短句漏法也同01；要补短句用 01B。"),
    "03.正片-纯繁体【TW识别+GalTransl】.bat": (
        "正片 纯繁体", "full.py",
        "--models tw --asr tw --sep --mo t",
        "只出繁体：识别/分离同01，短句漏法也同01；要补短句用 01B。"),
    "05.正片-快速不分离【large-v3 直识】.bat": (
        "正片 快速不分离", "full.py",
        "--models v3 --no-sep --mo bi",
        "召回优先：large-v3+原混音，不分离，最快。\n短句/轻声更容易出；BGM/气声可能误听，人名表记较弱。"),
    "06.音乐-OPED【滑窗识别+歌词吸附】.bat": (
        "歌曲 v3 滑窗", "full.py",
        "--models v3 --sep --song --mo bi",
        "歌曲：v3滑窗+歌词吸附，适合有歌词的OP/ED。"),
    "06B.音乐-TW识别【TransWithAI源+我们拆句】.bat": (
        "歌曲 TW", "full.py",
        "--models tw --asr tw --sep --song --mo bi --ass",
        "歌曲：TW识别+我们拆句，适合日文歌词清楚、要人名稳的歌。"),
}

MENU04 = r'''echo.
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
'''

MENU11 = r'''echo.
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
'''

BATCH07 = r'''echo.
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
"%PY%" "%INIT%\batch_queue.py" "%DIR%" --mo %MO% --fmt "%FMT%" --par %PAR% --models tw --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 批量中断，往上翻报错) else (echo. & echo ==== 全部完成，字幕在：%OUT% ====)
pause
exit /b 0
'''

FLAT15 = r'''@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
chcp 936 >nul
title 文件夹 原目录同名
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
"%PY%" "%INIT%\batch_queue.py" "%DIR%" --mo %MO% --fmt "%FMT%" --par 2 --models tw --same-dir --flat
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
echo         请确认 env 文件夹和 BAT 在同一目录；若 env 未安装，请在本机运行 scripts\setup_env.bat 重建
pause
exit /b 1

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1

:NOINIT
echo [ERROR] 找不到 %INIT%\batch_queue.py
echo         请确认 init 文件夹和 BAT 在同一目录
pause
exit /b 1
'''

LYR08 = r'''set "MEDIA="
if not "%~1"=="" set "MEDIA=%~1"
if "%MEDIA%"=="" set /p "MEDIA=把视频/音频拖进来后回车: "
for %%I in ("%MEDIA%") do set "MEDIA=%%~I"
if exist "%MEDIA%" goto MEDIA_OK
echo [ERROR] 文件不存在：%MEDIA%
pause
exit /b 1
:MEDIA_OK
set "LYR="
if not "%~2"=="" set "LYR=%~2"
if "%LYR%"=="" set /p "LYR=把歌词 txt 拖进来后回车: "
for %%I in ("%LYR%") do set "LYR=%%~I"
if exist "%LYR%" goto LYR_OK
echo [ERROR] 歌词不存在：%LYR%
pause
exit /b 1
:LYR_OK
echo.
echo   媒体：%MEDIA%
echo   歌词：%LYR%
echo.
"%PY%" "%INIT%\lyrics_align.py" "%MEDIA%" "%LYR%" --sep --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成，字幕在：%OUT% ====)
pause
exit /b 0
'''

BACK09 = r'''if "%~1"=="" (echo 把一个 *.translate.tsv 拖到本 BAT 上 & pause & exit /b 1)
echo.
echo   回填：%~nx1
"%PY%" "%INIT%\sub.py" --backfill "%~1" --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成 ====)
pause
exit /b 0
'''

HYMT10 = r'''if "%~1"=="" (echo 把一个日文 .srt 拖到本 BAT 上 & pause & exit /b 1)
set "PRESET=11"
set /p "PRESET=翻译预设 1=忠实 4=歌词 11=主编（默认 11）: "
if "%PRESET%"=="" set "PRESET=11"
echo.
echo   翻译：%~nx1   预设：%PRESET%
"%PY%" "%INIT%\hymt_tr.py" "%~1" %PRESET% --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成 ====)
pause
exit /b 0
'''

OLD12 = r'''if "%~1"=="" (echo 把视频拖到本 BAT 上 & pause & exit /b 1)
echo.
echo   旧版 sub.py：%~nx1
"%PY%" "%INIT%\sub.py" "%~1" --outdir "%OUT%"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成，字幕在：%OUT% ====)
pause
exit /b 0
'''

WIZ13 = r'''if "%~1"=="" (echo 把视频拖到本 BAT 上 & pause & exit /b 1)
"%PY%" "%INIT%\wizard.py" "%~1"
pause
exit /b 0
'''

SONG14 = r'''if "%~1"=="" (echo 把歌曲/视频拖到本 BAT 上 & pause & exit /b 1)
echo.
echo   旧版歌曲识别：%~nx1
"%PY%" "%INIT%\song.py" "%~1"
if errorlevel 1 (echo. & echo [失败] 往上翻报错) else (echo. & echo ==== 完成（字幕已写入 字幕输出）====)
pause
exit /b 0
'''


def write(name, text, note=""):
    if note:
        lines = text.split("\n")
        ins = []
        for ln in note.strip().splitlines():
            ins.append("REM " + ln)
            ins.append("echo   " + ln)
        for i, ln in enumerate(lines):
            if ln.startswith("title "):
                lines[i + 1:i + 1] = ins
                break
        text = "\n".join(lines)
    p = os.path.join(BASE, "启动器", name)
    with open(p, "w", encoding="gbk", errors="replace", newline="\r\n") as f:
        f.write(text)
    print("OK", name)


for name, (title, script, args, note) in BATS.items():
    write(name, HEAD.format(title=title, script=script) + TAIL.format(script=script, args=args), note)

write("04.正片-自选输出【TW识别+GalTransl】.bat",
      HEAD.format(title="正片 自选输出", script="full.py") + MENU04
      + TAIL.format(script="full.py",
                    args="--models tw --asr tw --sep --mo %MO% --fmt \"%FMT%\""),
      "自选：先选语言再选格式，默认ASS。识别同01，短句漏法同01；要补短句用01B。")

write("11.菜单版-自选引擎【full.py】.bat",
      HEAD.format(title="菜单版 自选引擎", script="full.py") + MENU11
      + TAIL.format(script="full.py", args="%ARGS%"),
      "菜单：可选TW/v3、语言、格式；自定义里可加 --recall v3 做二合一。")

write("07.整文件夹-批量【并行分离+串行识别】.bat",
      HEAD.format(title="整文件夹批量", script="batch_queue.py") + BATCH07,
      "批量：整文件夹，语言/格式同04；识别同01，短句漏法同01。")

write("15.文件夹-右键批量【原目录+同名】.bat", FLAT15,
      "原目录同名：右键文件夹空白处或拖文件夹；先选语言/格式；字幕写在视频旁边，文件名同视频。\n语言可多选（13/123），单选无后缀；多选时仅简体无后缀，其他语言保留 .bilingual/.繁/.ja 后缀。")

write("08.歌词对齐【强制对齐+文本100%】.bat",
      HEAD.format(title="歌词强制对齐", script="lyrics_align.py") + LYR08,
      "歌词对齐：已有歌词txt，强制对齐时间轴；不做ASR，不会补词。")

write("09.字幕回填【tsv回填成srt】.bat",
      HEAD.format(title="字幕回填", script="sub.py") + BACK09,
      "回填：人工翻译好的 tsv 转中文srt；不做识别。")

write("10.翻译-HyMT3【30B+纯CPU】.bat",
      HEAD.format(title="HyMT3 翻译", script="hymt_tr.py") + HYMT10,
      "HyMT3翻译：只翻日文srt，不识别；30B纯CPU很慢。")

write("12.旧版-字幕生成【sub.py】.bat",
      HEAD.format(title="旧版 sub.py", script="sub.py") + OLD12,
      "旧版入口：兼容老片/老参数，功能比01少。")

write("13.旧版-流水线向导【wizard.py】.bat",
      HEAD.format(title="旧版向导", script="wizard.py") + WIZ13,
      "旧版向导：交互式选模型/预设，兼容用。")

write("14.旧版-歌曲字幕【song.py】.bat",
      HEAD.format(title="旧版歌曲", script="song.py") + SONG14,
      "旧版歌曲：v3滑窗，兼容用；新歌优先06/06B。")




