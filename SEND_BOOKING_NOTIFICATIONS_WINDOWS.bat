@echo off
setlocal
cd /d "%~dp0"
echo ===============================================
echo   BOOK ME KENYA - REMINDERS AND EMAIL QUEUE
echo ===============================================
echo.
echo In-app reminders work without SMTP. Emails require SMTP configuration.
echo This processes notifications ONCE. It is not an always-on scheduler.
echo.
if not exist ".venv\Scripts\python.exe" (
    echo Missing virtual environment. Run SETUP_AND_START_WINDOWS.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" app.py run-notifications
pause
