@echo off
rem Forgot the user name or password? Double-click this.
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (echo Start the CRM once with start.bat first. & pause & exit /b 1)
venv\Scripts\python reset_login.py
pause
