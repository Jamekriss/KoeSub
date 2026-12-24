@echo off
setlocal EnableExtensions
chcp 936 >nul
title KoeSub - 生成字幕（可选）
cd /d "%~dp0"

set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=%~dp0"
for %%I in ("%TARGET%") do set "TARGET=%%~fI"

if not exist "%TARGET%" (
    echo [ERROR] 目标不存在: "%TARGET%"
    pause
    exit /b 1
)

set "PY=%~dp0env\Scripts\python.exe"
set "INIT=%~dp0init"
if not exist "%PY%" (
    echo [ERROR] 找不到 Python: "%PY%"
    pause
    exit /b 1
)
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
echo     1  C2 = Cohere2.0识别 + BS/尾段复检(按需) + 参考漏句补漏(有参考时) + 术语/校对 + GalTransl  [对白快；歌曲/ED/PV选2]
echo     2  MOSS精修 = MOSS-0.9B + BS/尾段复检(按需) + 漏句补漏 + 系列术语/校对 + Haas/Whisper二意见共识 + GalTransl  [默认推荐]
echo        注：MOSS共识在歌曲或同目录完整双语参考覆盖很高时自动跳过
echo     3  TW = TransWithAI识别 + Demucs人声分离 + GalTransl  [老流程，短句/轻声可能漏]
echo     4  屏幕字 OCR = FlowOCR画面文字(不看音轨) + 可选 GalTransl/HyMT翻译
echo     5  Galgame融合 = FlowOCR画面文字 + MOSS精修语音识别 + 重叠择优(OCR/语音取更全) + GalTransl
echo     6  Galgame融合 = FlowOCR画面文字 + C2(Cohere2.0)语音识别 + 重叠择优(OCR/语音取更全) + GalTransl
echo     7  Galgame双轨对比 = FlowOCR画面文字 + MOSS精修语音识别（不互补，同时保留；Default=MOSS语音 / Default1=OCR，OCR超30字自动换行） + GalTransl
echo     8  Galgame双轨对比 = FlowOCR画面文字 + C2(Cohere2.0)语音识别（不互补，同时保留；Default=C2语音 / Default1=OCR，OCR超30字自动换行） + GalTransl
:ASK_ENG
set "ENG="
set /p "ENG=请选择引擎 [1-8，回车=2 MOSS；5/6=Galgame融合；7/8=Galgame双轨对比]："
if not defined ENG set "ENG=2"
set "ENG=%ENG: =%"
if "%ENG%"=="1" (
    set "ENGINE=cohere"
    set "ENG_LABEL=C2: Cohere2.0 + BS/尾段按需 + 参考补漏 + 术语/校对 + GalTransl(无二意见共识)"
    goto ENG_OK
)
if "%ENG%"=="2" (
    set "ENGINE=moss"
    set "ENG_LABEL=MOSS精修: MOSS-0.9B + BS/尾段按需 + 漏句补漏 + 系列术语/校对 + Haas/Whisper共识 + GalTransl"
    goto ENG_OK
)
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
:ENG_OK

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
set /p "MO=请选择语言 [1简日双语(默认) / 2繁日双语 / 3纯简 / 4纯繁 / 5全部 / 6纯日，回车=1]："
if not defined MO set "MO=1"
set "MO=%MO: =%"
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

echo.
echo   格式:
echo     1  ASS（默认）
echo     2  SRT
echo     3  LRC 歌词
echo     4  SRT + ASS
echo     5  全部格式
:ASK_FMT
set "FMT="
set /p "FMTCH=请选择格式 [1-5，回车=1]："
if not defined FMTCH set "FMTCH=1"
set "FMTCH=%FMTCH: =%"
if "%FMTCH%"=="1" set "FMT=ass"
if "%FMTCH%"=="2" set "FMT=srt"
if "%FMTCH%"=="3" set "FMT=lrc"
if "%FMTCH%"=="4" set "FMT=srt,ass"
if "%FMTCH%"=="5" set "FMT=all"
if not defined FMT (
    echo   输入无效，请重新选择。
    goto ASK_FMT
)

echo.
echo   已有字幕:
echo     1  强制重新生成（默认，保证用最新引擎+最新翻译覆盖）
echo     2  跳过已有字幕
:ASK_FORCE
set "FORCE="
set /p "FORCE=请选择 [1-2，回车=1]："
if not defined FORCE set "FORCE=1"
set "FORCE=%FORCE: =%"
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

set "CMP_ARG="
set "CMP_LABEL=否"
echo.
echo   对比预览视频（左参考字幕组 / 右本流水线，默认截 90 秒；可选打码）:
echo     1  不生成（默认）
echo     2  生成：有参考字幕（自动找视频同目录 参考*.ass）
echo     3  生成：无参考（只看本流水线）
:ASK_CMP
set "CMP="
set /p "CMP=请选择 [1-3，回车=1]："
if not defined CMP set "CMP=1"
set "CMP=%CMP: =%"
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
set /p "MASK=请选择 [1-3，回车=2]："
if not defined MASK set "MASK=2"
set "MASK=%MASK: =%"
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
echo   译文: GalTransl 7B v3.7 (gal37vk/预设11)   语言: %MO%(%MO_LABEL%)   格式: %FMT%   强制重跑: %FORCE_LABEL%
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

"%PY%" "%INIT%\batch_queue.py" "%TARGET%" --engine %ENGINE% --mo %MO% --fmt "%FMT%" %FORCE_ARG% --par 2 --models tw --same-dir --flat %CMP_ARG%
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
REM  屏幕字 OCR 分支（FlowOCR：画面文字，不靠音轨）
REM  输出：每个视频同目录\屏幕字\片名\
REM ============================================================
:OCR_MENU
echo.
echo   画面类型:
echo     1  对话/字幕型 galgame（默认，按出现时间一条条出）
echo     2  整页型 / 静态说明页（漫画气泡、说明书，一页一条）
:ASK_OCR_MODE
set "OCRM="
set /p "OCRM=请选择画面类型 [1-2，回车=1]："
if not defined OCRM set "OCRM=1"
set "OCRM=%OCRM: =%"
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
set /p "OM=请选择 [1-5，回车=1]："
if not defined OM set "OM=1"
set "OM=%OM: =%"
if "%OM%"=="0" (
    set "OCR_MT_ARGS=--no-translate"
    goto OCR_RUN
)
if "%OM%"=="1" (
    set "OCR_MT_ARGS="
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