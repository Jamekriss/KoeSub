# KoeSub Windows 主环境安装脚本（PowerShell 7 / Windows PowerShell 5.1 均可）
# 用法：
#   powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1 -SkipCohere
param(
    [string]$Python = "py -3.11",
    [string]$TorchIndex = "https://download.pytorch.org/whl/cu124",
    [switch]$SkipCohere
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

function Invoke-Py {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "命令失败：$Exe $($Arguments -join ' ')" }
}

function Test-VenvUsable {
    param([string]$Exe)
    if (-not (Test-Path -LiteralPath $Exe)) { return $false }
    & $Exe -c "import sys" 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Reset-VenvIfBroken {
    param([string]$Dir, [string]$Name)
    $exe = Join-Path $Dir "Scripts\python.exe"
    if ((Test-Path -LiteralPath $exe) -and -not (Test-VenvUsable $exe)) {
        Write-Host "==> $Name 已损坏（多因从别的电脑拷贝，pyvenv.cfg 指向不存在的 Python），删除并重建：$Dir"
        Remove-Item -LiteralPath $Dir -Recurse -Force
    }
}

Write-Host "==> 检查 Python：$Python"
& py -3.11 --version
if ($LASTEXITCODE -ne 0) {
    throw "需要 Python 3.11（建议从 https://www.python.org/downloads/release/python-3119/ 安装，并勾选 Add to PATH）"
}

Write-Host "==> 创建主环境 env"
Reset-VenvIfBroken -Dir "$Root\env" -Name "主环境 env"
if (-not (Test-Path -LiteralPath "$Root\env\Scripts\python.exe")) {
    Invoke-Py "py" @("-3.11", "-m", "venv", "$Root\env")
}
$envPy = "$Root\env\Scripts\python.exe"
Invoke-Py $envPy @("-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools")
Write-Host "==> 安装 PyTorch（CUDA 12.4）"
Invoke-Py $envPy @("-m", "pip", "install", "torch==2.6.0", "torchaudio==2.6.0", "--index-url", $TorchIndex)
Write-Host "==> 安装主环境依赖 requirements.txt"
Invoke-Py $envPy @("-m", "pip", "install", "-r", "$Root\requirements.txt")

if (-not $SkipCohere) {
    Write-Host "==> 创建 Cohere Transcribe 2.0 隔离环境 env_cohere"
    Reset-VenvIfBroken -Dir "$Root\env_cohere" -Name "Cohere 环境 env_cohere"
    if (-not (Test-Path -LiteralPath "$Root\env_cohere\Scripts\python.exe")) {
        Invoke-Py "py" @("-3.11", "-m", "venv", "$Root\env_cohere")
    }
    $c2Py = "$Root\env_cohere\Scripts\python.exe"
    Invoke-Py $c2Py @("-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools")
    Invoke-Py $c2Py @("-m", "pip", "install", "torch==2.6.0", "torchaudio==2.6.0", "--index-url", $TorchIndex)
    Invoke-Py $c2Py @("-m", "pip", "install", "-r", "$Root\requirements-cohere.txt")
}

Write-Host ""
Write-Host "主环境安装完成。下一步（本脚本不会自动下载任何模型）："
Write-Host "  1) scripts\setup_flowocr.bat          （可选：安装屏幕字 OCR 运行环境）"
Write-Host "  2) 按 docs\MODELS.md 的下载地址与目录说明，手动下载并放置模型/运行时/OCR ONNX"
Write-Host "  3) env\Scripts\python.exe scripts\check_models.py --all"
Write-Host "  4) 需要换默认模型时编辑根目录 config.json"