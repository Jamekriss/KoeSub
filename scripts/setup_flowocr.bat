@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
echo ============================================================
echo  安装 FlowOCR 屏幕字 OCR 环境
echo  目标：init\flowocr_runtime\venv
echo  需要 Python 3.12 或 3.13（py 启动器）
echo ============================================================
set "PYEXE="
py -3.12 --version >nul 2>nul
if not errorlevel 1 set "PYEXE=py -3.12"
if not defined PYEXE (
  py -3.13 --version >nul 2>nul
  if not errorlevel 1 set "PYEXE=py -3.13"
)
if not defined PYEXE (
  echo [失败] 未找到 Python 3.12 / 3.13。请先安装，再重新运行本脚本。
  pause
  exit /b 1
)
if exist "init\flowocr_runtime\venv\Scripts\python.exe" (
  "init\flowocr_runtime\venv\Scripts\python.exe" -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo [修复] FlowOCR 运行环境已损坏（多因从别的电脑拷贝），删除后重建…
    rmdir /s /q "init\flowocr_runtime\venv"
  )
)
if not exist "init\flowocr_runtime\venv\Scripts\python.exe" (
  %PYEXE% -m venv "init\flowocr_runtime\venv"
  if errorlevel 1 exit /b 1
)
"init\flowocr_runtime\venv\Scripts\python.exe" -m pip install --upgrade pip wheel setuptools -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com
"init\flowocr_runtime\venv\Scripts\python.exe" -m pip install -r requirements-flowocr.txt -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com
if errorlevel 1 (
  echo [失败] FlowOCR 依赖安装失败。
  pause
  exit /b 1
)
echo.
echo FlowOCR 运行环境安装完成（此脚本不会下载任何模型）。
echo 请按 docs\MODELS.md 的「OCR 识别」手动下载 PP-OCRv6 ONNX 放到：
echo   init\flowocr_runtime\models\PP-OCRv6_medium_det_onnx\inference.onnx 与 inference.yml
echo   init\flowocr_runtime\models\PP-OCRv6_medium_rec_onnx\inference.onnx 与 inference.yml
echo 缺少时 17/22/23/24/25 号 BAT 会直接提示下载地址并退出，不会自动联网下载。
pause