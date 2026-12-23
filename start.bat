@echo off
setlocal
cd /d "%~dp0"

set "VENV_PY=%~dp0.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
  echo Creating virtual environment...
  python -m venv "%~dp0.venv"
  if errorlevel 1 (
    echo Failed to create .venv. Make sure Python 3.10 or newer is on PATH.
    pause
    exit /b 1
  )
)

"%VENV_PY%" -c "import flet, yt_dlp" >nul 2>&1
if errorlevel 1 (
  echo Installing dependencies...
  "%VENV_PY%" -m pip install -r "%~dp0requirements.txt"
  if errorlevel 1 (
    echo Dependency install failed.
    pause
    exit /b 1
  )
)

echo Starting YTVault...
"%VENV_PY%" -m pip install -q -U yt-dlp
"%VENV_PY%" "%~dp0main.py"
set "ERR=%ERRORLEVEL%"
if not "%ERR%"=="0" (
  echo.
  echo YTVault exited with code %ERR%.
  pause
)
exit /b %ERR%