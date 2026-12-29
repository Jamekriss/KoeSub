@echo off
if defined SUBAUTO_TS goto :eof
chcp 936 >nul
echo.
echo  是否给字幕文件名加时间戳后缀（防覆盖）？
echo    1 = 生成（默认）：视频名-2026-12-28-12-21-30.srt
echo    0 = 不生成：同名覆盖旧字幕
choice /c 10 /n /t 5 /d 1 /m "请选择 [1/0]（5秒后默认 1）: "
if errorlevel 2 set "SUBAUTO_TS=0"
if errorlevel 1 set "SUBAUTO_TS=1"
exit /b 0
