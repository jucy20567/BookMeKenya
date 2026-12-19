@echo off
setlocal
cd /d "%~dp0"
echo.
echo ========================================
echo       BOOK ME KENYA - LOCAL APP
echo ========================================
echo.
if not exist ".venv\Scripts\python.exe" (
    echo Creating the Python environment...
    py -m venv .venv
    if errorlevel 1 (
        echo ERROR: Could not create the virtual environment. Check Python installation.
        pause
        exit /b 1
    )
)
echo Installing required packages...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Package installation failed. Check your internet connection.
    pause
    exit /b 1
)
echo.
echo App starting. Visit: http://127.0.0.1:5000
echo Stop with Ctrl+C in this window.
echo.
".venv\Scripts\python.exe" app.py
pause
