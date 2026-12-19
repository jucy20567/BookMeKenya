@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo       M-PESA DARAJA SANDBOX CHECK ONLY
echo ============================================
echo.
echo This DOES NOT request or process a real payment.
echo Configure sandbox credentials in this terminal's environment first.
echo Do NOT type credentials into ChatGPT or publish them.
echo.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" tools\check_mpesa_sandbox.py
) else (
  py tools\check_mpesa_sandbox.py
)
echo.
pause
