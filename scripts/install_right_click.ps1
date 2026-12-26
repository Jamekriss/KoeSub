# 注册资源管理器右键菜单：在文件夹空白处右键 -> KoeSub 生成字幕
# 用法（在仓库根目录）：
#   powershell -ExecutionPolicy Bypass -File scripts\install_right_click.ps1
# 卸载：scripts\uninstall_right_click.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Bat = Join-Path $Root "启动器\右键_选择模式.bat"
if (-not (Test-Path -LiteralPath $Bat)) { throw "找不到入口：$Bat" }

$Key = "HKCU:\Software\Classes\Directory\Background\shell\KoeSub"
New-Item -Path $Key -Force | Out-Null
Set-ItemProperty -Path $Key -Name "MUIVerb" -Value "KoeSub 生成字幕"
Set-ItemProperty -Path $Key -Name "Icon" -Value "shell32.dll,-16753"
New-Item -Path "$Key\command" -Force | Out-Null
Set-ItemProperty -Path "$Key\command" -Name "(default)" -Value "`"$(Join-Path $env:SystemRoot 'System32\cmd.exe')`" /c `"`"$Bat`" `"%V`"`""

$KeyDir = "HKCU:\Software\Classes\Directory\shell\KoeSub"
New-Item -Path $KeyDir -Force | Out-Null
Set-ItemProperty -Path $KeyDir -Name "MUIVerb" -Value "KoeSub 生成字幕"
New-Item -Path "$KeyDir\command" -Force | Out-Null
Set-ItemProperty -Path "$KeyDir\command" -Name "(default)" -Value "`"$(Join-Path $env:SystemRoot 'System32\cmd.exe')`" /c `"`"$Bat`" `"%1`"`""

Write-Host "右键菜单已注册（当前用户）。入口：$Bat"
Write-Host "在文件夹空白处右键 -> KoeSub 生成字幕；卸载请运行 scripts\uninstall_right_click.ps1"