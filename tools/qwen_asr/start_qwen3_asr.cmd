@echo off
rem Local Qwen3-ASR server for YTVault voice search.
rem Same engine as ESP32_Assistent (llama.cpp + Qwen3-ASR-1.7B).
rem
rem Default: listen on 127.0.0.1:8080 (local only).
rem To allow other machines (e.g. Alex PC) to connect, change HOST to 0.0.0.0
rem and open port 8080 in the firewall.
rem
rem Paths follow the ESP32 project layout. Edit them if your models live elsewhere.

setlocal
set TOOLS=D:\AIProject\tools\llama
set MODEL=D:\AIProject\model\coder\ggml-org\Qwen3-ASR-1.7B-GGUF\Qwen3-ASR-1.7B-Q8_0.gguf
set MMPROJ=D:\AIProject\model\coder\ggml-org\Qwen3-ASR-1.7B-GGUF\mmproj-Qwen3-ASR-1.7B-Q8_0.gguf

rem Change to 0.0.0.0 if you want remote access (MSI -> Alex)
set HOST=127.0.0.1
set PORT=8080

if not exist "%MODEL%" (
  echo The model of the Qwen3-ASR is missing:
  echo   %MODEL%
  pause
  exit /b 1
)
if not exist "%TOOLS%\llama-server.exe" (
  echo The server of llama.cpp is missing:
  echo   %TOOLS%
  pause
  exit /b 1
)

cd /d "%TOOLS%"
echo Starting Qwen3-ASR on http://%HOST%:%PORT%
"%TOOLS%\llama-server.exe" -m "%MODEL%" --mmproj "%MMPROJ%" --host %HOST% --port %PORT% -ngl 99 --ctx-size 1024 --no-webui
