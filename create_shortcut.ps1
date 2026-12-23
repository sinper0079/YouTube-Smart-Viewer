# Create a Windows shortcut (YTVault.lnk) in this folder.
# Run once:  powershell -ExecutionPolicy Bypass -File create_shortcut.ps1
# Then pin the shortcut to the taskbar or Start menu.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$bat = Join-Path $root "start.bat"
$ico = Join-Path $root "assets\ytvault.ico"
$lnk = Join-Path $root "YTVault.lnk"

if (-not (Test-Path $bat)) { throw "start.bat not found" }

$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($lnk)
$sc.TargetPath = $bat
$sc.WorkingDirectory = $root
$sc.WindowStyle = 7
$sc.Description = "YTVault - YouTube Downloader & Streamer"
if (Test-Path $ico) { $sc.IconLocation = $ico }
$sc.Save()

Write-Host "Created $lnk"
Write-Host "Right-click it -> Pin to taskbar / Pin to Start"
