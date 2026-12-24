@echo off
setlocal
cd /d "%~dp0"

set "TARGET=%~dp0start.bat"
set "ICON=%~dp0assets\ytvault.ico"
set "LINK=%USERPROFILE%\Desktop\YTVault.lnk"

if not exist "%ICON%" (
  echo Missing %ICON%
  pause
  exit /b 1
)

powershell -NoProfile -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%LINK%');" ^
  "$s.TargetPath = '%TARGET%';" ^
  "$s.WorkingDirectory = '%~dp0';" ^
  "$s.IconLocation = '%ICON%';" ^
  "$s.Description = 'YTVault';" ^
  "$s.Save()"

if exist "%LINK%" (
  echo Created %LINK%
) else (
  echo Failed to create shortcut.
  pause
  exit /b 1
)
endlocal
