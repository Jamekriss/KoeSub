@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
echo ============================================================
echo  KoeSub 环境安装
echo  主环境 env  ^(Python 3.11 + PyTorch CUDA 12.1 + 依赖^)
echo  可选 Cohere 隔离环境 env_cohere
echo  可选 FlowOCR 环境 init\flowocr_runtime\venv
echo ============================================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_env.ps1"
if errorlevel 1 (
  echo.
  echo [失败] 主环境安装未完成，请查看上方日志。
  pause
  exit /b 1
)
echo.
choice /c YN /m "是否继续安装 FlowOCR 屏幕字环境（需要 Python 3.12/3.13）"
if errorlevel 2 goto done
call "%~dp0setup_flowocr.bat"
:done
echo.
echo 全部完成。下一步（不会自动下载模型，请按 docs\MODELS.md 手动下载）：
echo   env\Scripts\python.exe scripts\check_models.py --all
pause