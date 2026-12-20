@echo off
cd /d "%~dp0"
if not exist "..\.venv-tts\Scripts\python.exe" (
  echo Chua co moi truong Python cho giong doc VieNeu. Xem webapp\docs\tts.md.
  pause
  exit /b 1
)
"..\.venv-tts\Scripts\python.exe" -m uvicorn tts_service:app --host 127.0.0.1 --port 8013
