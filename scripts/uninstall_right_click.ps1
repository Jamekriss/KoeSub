# 卸载 KoeSub 资源管理器右键菜单（仅当前用户）
# 用法：powershell -ExecutionPolicy Bypass -File scripts\uninstall_right_click.ps1
$ErrorActionPreference = "SilentlyContinue"
Remove-Item -Path "HKCU:\Software\Classes\Directory\Background\shell\KoeSub" -Recurse -Force
Remove-Item -Path "HKCU:\Software\Classes\Directory\shell\KoeSub" -Recurse -Force
Write-Host "KoeSub 右键菜单已移除。"