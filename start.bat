@echo off
rem Double-click to start the CRM. The first run installs what it needs.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist venv\Scripts\python.exe (
  %PY% -m venv venv || (echo Install Python 3.10 or newer from python.org, then try again. & pause & exit /b 1)
  venv\Scripts\python -m pip install -r requirements.txt || (echo Could not install. Check the internet connection. & rmdir /s /q venv & pause & exit /b 1)
)
start "" http://localhost:8790
rem Kept on one line on purpose: an update may replace this file while it runs.
venv\Scripts\python server.py & pause & exit /b
