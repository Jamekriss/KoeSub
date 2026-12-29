@echo off
setlocal EnableExtensions
chcp 936 >nul
title KoeSub - 生成字幕（可选）
cd /d "%~dp0.."

set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=%~dp0.."
for %%I in ("%TARGET%") do set "TARGET=%%~fI"

if not exist "%TARGET%" (
    echo [ERROR] 目标不存在: "%TARGET%"
    pause
    exit /b 1
)

set "PY=%~dp0..\env\Scripts\python.exe"
if defined KOESUB_PYTHON if exist "%KOESUB_PYTHON%" set "PY=%KOESUB_PYTHON%"
set "INIT=%~dp0..\init"
if not exist "%PY%" (
    echo [ERROR] 找不到 Python: "%PY%"
    pause
    exit /b 1
)
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto BADENV
if not exist "%INIT%\batch_queue.py" (
    echo [ERROR] 找不到 batch_queue.py
    pause
    exit /b 1
)

echo.
echo ============================================
echo   KoeSub 生成字幕
echo   目标: %TARGET%
echo ============================================
echo.
echo   识别引擎与具体组合:
echo     1  C2 = Cohere2.0识别 + BS/尾段复检(按需) + 参考漏句补漏(有参考时) + 术语/校对 + GalTransl  [对白快]
echo     2  MOSS精修 = MOSS-0.9B + BS/尾段复检(按需) + 漏句补漏 + 系列术语/校对 + Haas/Whisper二意见共识 + GalTransl  [默认推荐]
echo        注：MOSS共识在歌曲或同目录完整双语参考覆盖很高时自动跳过
echo     3  TW = TransWithAI识别 + Demucs人声分离 + GalTransl  [老流程，短句/轻声可能漏]
echo     4  屏幕字 OCR = FlowOCR画面文字(不看音轨) + 可选 GalTransl/HyMT翻译
echo     5  Galgame融合 = FlowOCR画面文字 + MOSS精修语音识别 + 重叠择优(OCR/语音取更全) + GalTransl
echo     6  Galgame融合 = FlowOCR画面文字 + C2(Cohere2.0)语音识别 + 重叠择优(OCR/语音取更全) + GalTransl
echo     7  Galgame双轨对比 = FlowOCR画面文字 + MOSS精修语音识别（不互补，同时保留；Default=MOSS语音 / Default1=OCR，OCR超30字自动换行） + GalTransl
echo     8  Galgame双轨对比 = FlowOCR画面文字 + C2(Cohere2.0)语音识别（不互补，同时保留；Default=C2语音 / Default1=OCR，OCR超30字自动换行） + GalTransl
echo     9  OCR只识别 = FlowOCR画面文字，不翻译，直接在视频旁输出同名 .ass/.srt（格式可选）
echo     G  GLM-OCR Q8测试（OCR+翻译） = 画面文字 OCR + GalTransl（默认日文底部+中文底部，可选顶部日文+底部中文）
echo     H  GLM-OCR Q8测试（仅识别） = 画面文字 OCR，不翻译，视频旁输出同名 .ass/.srt
:ASK_ENG
set "ENG="
set "FAST_DEFAULT="
set /p "ENG=请选择引擎 [1-9，回车=2 MOSS；5/6=Galgame融合；7/8=Galgame双轨；9=OCR只识别；G/H=GLM-OCR测试；引擎号后加0=后面选项全部默认1，如10/20/30/40/70/90]："
if not defined ENG set "ENG=2"
set "ENG=%ENG: =%"
if not "%ENG%"=="" if "%ENG:~-1%"=="0" if not "%ENG%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "ENG=%ENG:~0,-1%"
if "%ENG%"=="1" (
    set "ENGINE=cohere"
    set "ENG_LABEL=C2: Cohere2.0 + BS/尾段按需 + 参考补漏 + 术语/校对 + GalTransl(无二意见共识)"
    goto ENG_OK
)
if "%ENG%"=="2" goto ASK_MOSS_FAST
if "%ENG%"=="3" (
    set "ENGINE=tw"
    set "ENG_LABEL=TW老流程: TransWithAI + Demucs人声分离 + GalTransl"
    goto ENG_OK
)
if "%ENG%"=="4" (
    set "ENGINE=ocr"
    goto OCR_MENU
)
if "%ENG%"=="5" goto GAL_MOSS
if "%ENG%"=="6" goto GAL_C2
if "%ENG%"=="7" goto GAL_MOSS_DUAL
if "%ENG%"=="8" goto GAL_C2_DUAL
if "%ENG%"=="9" goto OCR_ONLY
if /i "%ENG%"=="G" goto GLM_TR
if /i "%ENG%"=="H" goto GLM_ONLY
echo   输入无效，请重新选择。
goto ASK_ENG
:GAL_MOSS
call "%~dp022.正片-Galgame【OCR+MOSS融合】.bat" "%TARGET%"
exit /b %ERRORLEVEL%
:GAL_C2
call "%~dp023.正片-Galgame【OCR+C2融合】.bat" "%TARGET%"
exit /b %ERRORLEVEL%
:GAL_MOSS_DUAL
call "%~dp024.正片-Galgame【OCR+MOSS双轨对比】.bat" "%TARGET%"
exit /b %ERRORLEVEL%
:GAL_C2_DUAL
call "%~dp025.正片-Galgame【OCR+C2双轨对比】.bat" "%TARGET%"
exit /b %ERRORLEVEL%
:ASK_MOSS_FAST
if defined FAST_DEFAULT (
    set "ENGINE=moss"
    set "ENG_LABEL=MOSS精修: MOSS-0.9B + BS/尾段按需 + 漏句补漏 + 系列术语/校对 + Haas/Whisper共识 + GalTransl"
    goto ENG_OK
)
echo.
echo   MOSS 速度模式:
echo     1  原版精修（默认，含 Haas/Whisper 第二意见共识，最稳但慢）
echo     2  快速精修（保留 MOSS 识别 + 术语/校对 + GalTransl 精翻，跳过第二意见共识，约省 3 分钟）
:ASK_MOSS_FAST_IN
set "MF="
set "FAST_DEFAULT="
set /p "MF=请选择 [1-2，回车=1；输入10/20=选好并默认后面全1]："
if not defined MF set "MF=1"
set "MF=%MF: =%"
if not "%MF%"=="" if "%MF:~-1%"=="0" if not "%MF%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "MF=%MF:~0,-1%"
if "%MF%"=="1" (
    set "ENGINE=moss"
    set "ENG_LABEL=MOSS精修: MOSS-0.9B + BS/尾段按需 + 漏句补漏 + 系列术语/校对 + Haas/Whisper共识 + GalTransl"
    goto ENG_OK
)
if "%MF%"=="2" (
    set "ENGINE=moss_fast"
    set "ENG_LABEL=MOSS快速精翻: MOSS-0.9B + BS/尾段按需 + 漏句补漏 + 系列术语/校对 + GalTransl(跳过二意见共识)"
    goto ENG_OK
)
echo   输入无效，请重新选择。
goto ASK_MOSS_FAST_IN

:ENG_OK

if defined FAST_DEFAULT (
    set "SONG_ARG=--no-song"
    set "SONG_LABEL=否（普通正片/对白）"
    set "MO=1"
    set "MO_LABEL=简日双语"
    set "FMT=ass"
    set "FORCE_ARG=--force"
    set "FORCE_LABEL=是（强制重新生成）"
    set "CMP_ARG="
    goto CMP_DONE
)

echo.
echo   内容类型（无法自动判断 OP/ED，交给你选）:
echo     1  普通正片/对白（默认）
echo     2  歌曲 OP/ED/PV（整首按歌词处理）
:ASK_SONG
set "SONGCH="
set "FAST_DEFAULT="
set /p "SONGCH=请选择 [1-2，回车=1；也可输入10/20=选好并默认后面全1]："
if not defined SONGCH set "SONGCH=1"
set "SONGCH=%SONGCH: =%"
if not "%SONGCH%"=="" if "%SONGCH:~-1%"=="0" if not "%SONGCH%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "SONGCH=%SONGCH:~0,-1%"
if "%SONGCH%"=="1" (
    set "SONG_ARG=--no-song"
    set "SONG_LABEL=否（普通正片/对白）"
    goto SONG_OK
)
if "%SONGCH%"=="2" (
    set "SONG_ARG=--song"
    set "SONG_LABEL=是（OP/ED/PV 歌曲）"
    goto SONG_OK
)
echo   输入无效，请重新选择。
goto ASK_SONG
:SONG_OK
if defined FAST_DEFAULT (
    set "MO=1"
    set "MO_LABEL=简日双语"
    set "FMT=ass"
    set "FORCE_ARG=--force"
    set "FORCE_LABEL=是（强制重新生成）"
    set "CMP_ARG="
    goto CMP_DONE
)

echo.
echo   语言:
echo     1  简日双语（默认）
echo     2  繁日双语
echo     3  纯简体
echo     4  纯繁体
echo     5  全部语言（简日+繁日+简+繁；按模型分类目录输出）
echo     6  纯日文（同目录同名输出）
echo     0  取消
:ASK_MO
set "MO="
set "FAST_DEFAULT="
set /p "MO=请选择语言 [1简日双语(默认) / 2繁日双语 / 3纯简 / 4纯繁 / 5全部 / 6纯日，回车=1；输入10/20等=选好并默认后面全1]："
if not defined MO set "MO=1"
set "MO=%MO: =%"
if not "%MO%"=="" if "%MO:~-1%"=="0" if not "%MO%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "MO=%MO:~0,-1%"
if "%MO%"=="0" exit /b 0
if "%MO%"=="1" goto MO_OK
if "%MO%"=="2" goto MO_OK
if "%MO%"=="3" goto MO_OK
if "%MO%"=="4" goto MO_OK
if "%MO%"=="5" (
    set "MO=6"
    goto MO_OK
)
if "%MO%"=="6" (
    set "MO=5"
    goto MO_OK
)
echo   输入无效，请重新选择。
goto ASK_MO
:MO_OK
set "MO_LABEL=简日双语"
if "%MO%"=="2" set "MO_LABEL=繁日双语"
if "%MO%"=="3" set "MO_LABEL=纯简体"
if "%MO%"=="4" set "MO_LABEL=纯繁体"
if "%MO%"=="6" set "MO_LABEL=全部语言（分类目录）"
if "%MO%"=="5" set "MO_LABEL=纯日文（同目录同名）"
if defined FAST_DEFAULT (
    set "FMT=ass"
    set "FORCE_ARG=--force"
    set "FORCE_LABEL=是（强制重新生成）"
    set "CMP_ARG="
    goto CMP_DONE
)

echo.
echo   格式:
echo     1  ASS（默认）
echo     2  SRT
echo     3  LRC 歌词
echo     4  SRT + ASS
echo     5  全部格式
:ASK_FMT
set "FMT="
set "FAST_DEFAULT="
set /p "FMTCH=请选择格式 [1-5，回车=1；输入10/20等=选好并默认后面全1]："
if not defined FMTCH set "FMTCH=1"
set "FMTCH=%FMTCH: =%"
if not "%FMTCH%"=="" if "%FMTCH:~-1%"=="0" if not "%FMTCH%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "FMTCH=%FMTCH:~0,-1%"
if "%FMTCH%"=="1" set "FMT=ass"
if "%FMTCH%"=="2" set "FMT=srt"
if "%FMTCH%"=="3" set "FMT=lrc"
if "%FMTCH%"=="4" set "FMT=srt,ass"
if "%FMTCH%"=="5" set "FMT=all"
if not defined FMT (
    echo   输入无效，请重新选择。
    goto ASK_FMT
)
if defined FAST_DEFAULT (
    set "FORCE_ARG=--force"
    set "FORCE_LABEL=是（强制重新生成）"
    set "CMP_ARG="
    goto CMP_DONE
)

echo.
echo   已有字幕:
echo     1  强制重新生成（默认，保证用最新引擎+最新翻译覆盖）
echo     2  跳过已有字幕
:ASK_FORCE
set "FORCE="
set "FAST_DEFAULT="
set /p "FORCE=请选择 [1-2，回车=1；输入10/20=选好并默认后面全1]："
if not defined FORCE set "FORCE=1"
set "FORCE=%FORCE: =%"
if not "%FORCE%"=="" if "%FORCE:~-1%"=="0" if not "%FORCE%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "FORCE=%FORCE:~0,-1%"
if "%FORCE%"=="1" (
    set "FORCE_ARG=--force"
    set "FORCE_LABEL=是（强制重新生成）"
    goto FORCE_OK
)
if "%FORCE%"=="2" (
    set "FORCE_ARG="
    set "FORCE_LABEL=否（跳过已有）"
    goto FORCE_OK
)
echo   输入无效，请重新选择。
goto ASK_FORCE
:FORCE_OK
if defined FAST_DEFAULT (
    set "CMP_ARG="
    goto CMP_DONE
)

set "CMP_ARG="
set "CMP_LABEL=否"
echo.
echo   对比预览视频（左参考字幕组 / 右本流水线，默认截 90 秒；可选打码）:
echo     1  不生成（默认）
echo     2  生成：有参考字幕（自动找视频同目录 参考*.ass）
echo     3  生成：无参考（只看本流水线）
:ASK_CMP
set "CMP="
set "FAST_DEFAULT="
set /p "CMP=请选择 [1-3，回车=1；输入10/20/30=选好并默认后面全1]："
if not defined CMP set "CMP=1"
set "CMP=%CMP: =%"
if not "%CMP%"=="" if "%CMP:~-1%"=="0" if not "%CMP%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "CMP=%CMP:~0,-1%"
if defined FAST_DEFAULT if "%CMP%"=="1" goto CMP_DONE
if defined FAST_DEFAULT if "%CMP%"=="2" (
    set "CMP_ARG=--compare-video --compare-mask none"
    set "CMP_LABEL=是（自动找参考字幕）"
    set "MASK_LABEL=不打码"
    goto CMP_DONE
)
if defined FAST_DEFAULT if "%CMP%"=="3" (
    set "CMP_ARG=--compare-video --compare-ref none --compare-mask none"
    set "CMP_LABEL=是（单画面无参考）"
    set "MASK_LABEL=不打码"
    goto CMP_DONE
)
if "%CMP%"=="1" goto CMP_DONE
if "%CMP%"=="2" (
    set "CMP_ARG=--compare-video"
    set "CMP_LABEL=是（自动找参考字幕）"
    goto ASK_MASK
)
if "%CMP%"=="3" (
    set "CMP_ARG=--compare-video --compare-ref none"
    set "CMP_LABEL=是（单画面无参考）"
    goto ASK_MASK
)
echo   输入无效，请重新选择。
goto ASK_CMP

:ASK_MASK
echo.
echo   对比视频打码（字幕和左上角标签保持清晰；薄码/厚码/不打码）:
echo     1  不打码
echo     2  薄码（默认，轻度模糊）
echo     3  厚码（重度模糊，只看字幕）
set "MASK="
set "FAST_DEFAULT="
set /p "MASK=请选择 [1-3，回车=2；输入10/20/30=选好]："
if not defined MASK set "MASK=2"
set "MASK=%MASK: =%"
if not "%MASK%"=="" if "%MASK:~-1%"=="0" if not "%MASK%"=="0" set "MASK=%MASK:~0,-1%"
if "%MASK%"=="1" (
    set "CMP_ARG=%CMP_ARG% --compare-mask none"
    set "MASK_LABEL=不打码"
    goto CMP_DONE
)
if "%MASK%"=="2" (
    set "CMP_ARG=%CMP_ARG% --compare-mask light"
    set "MASK_LABEL=薄码"
    goto CMP_DONE
)
if "%MASK%"=="3" (
    set "CMP_ARG=%CMP_ARG% --compare-mask heavy"
    set "MASK_LABEL=厚码"
    goto CMP_DONE
)
echo   输入无效，请重新选择。
goto ASK_MASK
:CMP_DONE

echo.
echo ============================================
echo   组合: %ENG_LABEL%
echo   译文: GalTransl 7B v3.7 (gal37vk/预设11)   歌曲: %SONG_LABEL%   语言: %MO%(%MO_LABEL%)   格式: %FMT%   强制重跑: %FORCE_LABEL%
if "%MO%"=="6" (
    echo   输出: 视频同目录 KoeSub AI翻译[识别+翻译模型][SRT/ASS] 分类目录 + 视频旁同名简体 .ass
) else (
    echo   输出: 视频同目录（与视频同名）
)
if defined CMP_ARG echo   对比预览: %CMP_LABEL% / 打码：%MASK_LABEL%
if not defined CMP_ARG echo   对比预览: 否
echo ============================================
echo.
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"

"%PY%" "%INIT%\batch_queue.py" "%TARGET%" --engine %ENGINE% --mo %MO% --fmt "%FMT%" %FORCE_ARG% --par 2 --models tw --mt gal37vk --preset 11 --same-dir --flat %SONG_ARG% %CMP_ARG%
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [ERROR] 任务失败，退出码 %RC%。请把上面的报错发给我。
) else (
    if "%MO%"=="6" (
    echo [OK] 完成，字幕已分类写入 KoeSub AI翻译[模型链] 目录，视频旁有同名简体 .ass。
) else (
    echo [OK] 完成，字幕已写到视频旁边。
)
)
pause
exit /b %RC%

REM ============================================================
REM  OCR只识别分支（不翻译，视频旁同名 ASS/SRT）
REM ============================================================
:OCR_ONLY
if defined FAST_DEFAULT (
    set "OCRM=1"
    set "MODE_ARG="
    set "OCRFMT=ass"
    goto OCR_ONLY_RUN
)
echo.
echo   画面类型:
echo     1  对话/字幕型 galgame（默认，按出现时间一条条出）
echo     2  整页型 / 静态说明页（漫画气泡、说明书，一页一条）
:ASK_OCR_ONLY_MODE
set "OCRM="
set "FAST_DEFAULT="
set /p "OCRM=请选择画面类型 [1-2，回车=1；输入10/20=选好并默认格式为ASS]："
if not defined OCRM set "OCRM=1"
set "OCRM=%OCRM: =%"
if not "%OCRM%"=="" if "%OCRM:~-1%"=="0" if not "%OCRM%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "OCRM=%OCRM:~0,-1%"
if "%OCRM%"=="1" (
    set "MODE_ARG="
    goto OCR_ONLY_FMT
)
if "%OCRM%"=="2" (
    set "MODE_ARG=--mode page"
    goto OCR_ONLY_FMT
)
echo   输入无效，请重新选择。
goto ASK_OCR_ONLY_MODE
:OCR_ONLY_FMT
if defined FAST_DEFAULT (
    set "OCRFMT=ass"
    goto OCR_ONLY_RUN
)
echo.
echo   输出格式（视频旁同名，例：1.mp4 -^> 1.ass / 1.srt）:
echo     1  ASS（默认）
echo     2  SRT
echo     3  ASS + SRT 全部都要
:ASK_OCR_ONLY_FMT
set "OF="
set "FAST_DEFAULT="
set /p "OF=请选择 [1-3，回车=1；输入10/20/30=选好并默认后面全1]："
if not defined OF set "OF=1"
set "OF=%OF: =%"
if not "%OF%"=="" if "%OF:~-1%"=="0" if not "%OF%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "OF=%OF:~0,-1%"
if "%OF%"=="1" set "OCRFMT=ass"
if "%OF%"=="2" set "OCRFMT=srt"
if "%OF%"=="3" set "OCRFMT=srt,ass"
if not defined OCRFMT (
    echo   输入无效，请重新选择。
    goto ASK_OCR_ONLY_FMT
)
:OCR_ONLY_RUN
echo.
echo ============================================
echo   引擎: OCR只识别（FlowOCR，不翻译）   画面: %OCRM%   格式: %OCRFMT%
echo   输出: 视频同目录同名文件（1.mp4 -^> 1.ass / 1.srt）
echo   日志: 运行记录\时间_屏幕字_片名\run.txt / run.log
echo ============================================
echo.
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
"%PY%" -X utf8 "%INIT%\flow_ocr.py" "%TARGET%" %MODE_ARG% --no-translate --flat --fmt "%OCRFMT%"
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [ERROR] 任务失败，退出码 %RC%。请把上面的报错发给我。
) else (
    echo [OK] 完成，同名 OCR 字幕已写到视频旁边。
)
pause
exit /b %RC%

REM ============================================================
REM  屏幕字 OCR 分支（FlowOCR：画面文字，不靠音轨）
REM  输出：每个视频同目录\屏幕字\片名\
REM ============================================================
:OCR_MENU
if defined FAST_DEFAULT (
    set "OCRM=1"
    set "MODE_ARG="
    set "OCR_MT_ARGS=--mt gal37vk"
    goto OCR_RUN
)
echo.
echo   画面类型:
echo     1  对话/字幕型 galgame（默认，按出现时间一条条出）
echo     2  整页型 / 静态说明页（漫画气泡、说明书，一页一条）
:ASK_OCR_MODE
set "OCRM="
set "FAST_DEFAULT="
set /p "OCRM=请选择画面类型 [1-2，回车=1；输入10/20=选好并默认翻译为1]："
if not defined OCRM set "OCRM=1"
set "OCRM=%OCRM: =%"
if not "%OCRM%"=="" if "%OCRM:~-1%"=="0" if not "%OCRM%"=="0" set "FAST_DEFAULT=1"
if defined FAST_DEFAULT set "OCRM=%OCRM:~0,-1%"
if "%OCRM%"=="1" (
    set "MODE_ARG="
    goto OCR_MT
)
if "%OCRM%"=="2" (
    set "MODE_ARG=--mode page"
    goto OCR_MT
)
echo   输入无效，请重新选择。
goto ASK_OCR_MODE

:OCR_MT
if defined FAST_DEFAULT (
    set "OCR_MT_ARGS=--mt gal37vk"
    goto OCR_RUN
)
echo.
echo   翻译模型:
echo     1  gal37vk（默认，Sakura-Galtransl 7B v3.7 极速版）
echo     2  galvk（GalTransl 7B v2.6 极速版，旧默认）
echo     3  gal4vk（GalTransl v4 4B，最省资源）
echo     4  hymt7（Hy-MT3 7B）
echo     5  all（四款全跑对比：gal37vk,galvk,gal4vk,hymt7）
echo     0  只识别日文，不翻译
:ASK_OCR_MT
set "OM="
set /p "OM=请选择 [1-5，回车=1；输入10/20等=选好]："
if not defined OM set "OM=1"
set "OM=%OM: =%"
if not "%OM%"=="" if "%OM:~-1%"=="0" if not "%OM%"=="0" set "OM=%OM:~0,-1%"
if "%OM%"=="0" (
    set "OCR_MT_ARGS=--no-translate"
    goto OCR_RUN
)
if "%OM%"=="1" (
    set "OCR_MT_ARGS=--mt gal37vk"
    goto OCR_RUN
)
if "%OM%"=="2" (
    set "OCR_MT_ARGS=--mt galvk"
    goto OCR_RUN
)
if "%OM%"=="3" (
    set "OCR_MT_ARGS=--mt gal4vk"
    goto OCR_RUN
)
if "%OM%"=="4" (
    set "OCR_MT_ARGS=--mt hymt7"
    goto OCR_RUN
)
if "%OM%"=="5" (
    set "OCR_MT_ARGS=--mt all"
    goto OCR_RUN
)
echo   输入无效，请重新选择。
goto ASK_OCR_MT

:OCR_RUN
echo.
echo ============================================
echo   引擎: 屏幕字OCR（FlowOCR）   画面: %OCRM%   翻译: %OCR_MT_ARGS%
echo   输出: 视频同目录\屏幕字\片名\ + KoeSub AI翻译[百度飞桨PP-OCRv6识别+翻译模型][SRT]/[ASS] 分类目录 + 视频旁同名简体 .ass
echo   日志: 运行记录\时间_屏幕字_片名\run.txt / run.log
echo ============================================
echo.
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
"%PY%" -X utf8 "%INIT%\flow_ocr.py" "%TARGET%" %MODE_ARG% %OCR_MT_ARGS%
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [ERROR] 任务失败，退出码 %RC%。请把上面的报错发给我。
) else (
    echo [OK] 完成，字幕已写到 视频同目录\屏幕字\ 和 KoeSub AI翻译 分类目录，视频旁有同名简体 .ass。
)
set "OUTOPEN="
if exist "%TARGET%\" (
    set "OUTOPEN=%TARGET%\屏幕字"
) else (
    for %%A in ("%TARGET%") do set "OUTOPEN=%%~dpA屏幕字"
)
if defined OUTOPEN if exist "%OUTOPEN%" start "" explorer "%OUTOPEN%"
pause
exit /b %RC%

REM ============================================================
REM  GLM-OCR Q8 测试分支（独立，不影响原 PP-OCRv6 流程）
REM ============================================================
:GLM_TR
set "SUBAUTO_TS=1"
echo.
echo   输出内容:
echo     1  中日双语（日文底部 + 中文底部）【默认】
echo     2  中日双语（顶部日文 + 底部中文）
echo     0  取消
set "GO="
set /p "GO=请选择 [1-2，回车=1]："
if not defined GO set "GO=1"
set "GO=%GO: =%"
if "%GO%"=="0" exit /b 0
set "OO=bi"
if "%GO%"=="2" set "OO=bi_tb"
echo.
echo ============================================
echo   引擎: GLM-OCR Q8（OCR+翻译，固定 GalTransl 7B v3.7）   输出内容: %OO%
echo   输出: 视频同目录\屏幕字\片名 + 分类目录；文件名带时间戳防覆盖
echo ============================================
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
"%PY%" -X utf8 "%INIT%\flow_ocr.py" "%TARGET%" --ocr-engine glm --ocr-out %OO% --mt gal37vk
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [ERROR] GLM-OCR 任务失败，退出码 %RC%。请把上面的报错发给我。
) else (
    echo [OK] 完成：GLM-OCR 字幕已生成（见上方 产物 路径）。
)
pause
exit /b %RC%

:GLM_ONLY
set "SUBAUTO_TS=1"
echo.
echo   输出内容:
echo     1  中日双语（日文底部 + 中文底部）【默认】
echo     2  中日双语（顶部日文 + 底部中文）
echo     0  取消
set "GO="
set /p "GO=请选择 [1-2，回车=1]："
if not defined GO set "GO=1"
set "GO=%GO: =%"
if "%GO%"=="0" exit /b 0
set "OO=bi"
if "%GO%"=="2" set "OO=bi_tb"
echo.
echo ============================================
echo   引擎: GLM-OCR Q8（仅识别，不翻译）   输出内容: %OO%
echo   输出: 视频同目录同名 .ass/.srt（文件名带时间戳防覆盖）
echo ============================================
set "PYTHONIOENCODING=gbk:replace"
set "PYTHONUTF8=0"
"%PY%" -X utf8 "%INIT%\flow_ocr.py" "%TARGET%" --ocr-engine glm --ocr-out %OO% --no-translate --flat --fmt "ass,srt"
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo [ERROR] GLM-OCR 任务失败，退出码 %RC%。请把上面的报错发给我。
) else (
    echo [OK] 完成：GLM-OCR 原文已写到视频旁边。
)
pause
exit /b %RC%

:BADENV
echo [ERROR] Python 环境已损坏，无法启动：%PY%
echo         常见原因：env 是从别的电脑拷过来的，pyvenv.cfg 里写死了原电脑的 Python 路径。
echo         请删除项目根目录的 env 文件夹，在本机运行 scripts\setup_env.bat 重建；
echo         或设置环境变量 KOESUB_PYTHON 指向本机已装好依赖的 python.exe。
pause
exit /b 1
