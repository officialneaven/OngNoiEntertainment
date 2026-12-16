@echo off
cd /d "%~dp0"
set ONG_YOUTUBE_WATCH=1
python -m uvicorn main:app --host 127.0.0.1 --port 8000
pause