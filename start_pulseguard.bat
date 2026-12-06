@echo off
cd /d "%~dp0"
echo Starting PulseGuard on http://127.0.0.1:8000 ...
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000/"
python run.py
