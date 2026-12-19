@echo off
setlocal
cd /d "%~dp0"
echo.
echo ===============================================
echo   BOOK ME KENYA - COPY PREVIOUS ACCOUNT DATA
 echo ===============================================
echo.
echo IMPORTANT: Stop the OLD Book Me Kenya app first using Ctrl+C.
echo.
echo Open File Explorer and find the OLD project folder.
echo Copy its folder path from the address bar, then paste it below.
echo For example: C:\Users\YourName\Downloads\BookMeKenya_Launch_Prep
set /p "OLD=Old project folder path: "
if not defined OLD goto :missing
if not exist "%OLD%\bookme_platform.db" goto :missing
if exist "%~dp0bookme_platform.db" goto :exists
copy /Y "%OLD%\bookme_platform.db" "%~dp0bookme_platform.db" >nul
if errorlevel 1 goto :failure
if exist "%OLD%\.bookme_secret" (
    if not exist "%~dp0.bookme_secret" copy /Y "%OLD%\.bookme_secret" "%~dp0.bookme_secret" >nul
)
echo.
echo Data copied. The original database was not changed.
echo If you used BOOKME_SECRET_KEY environment variable before, keep it unchanged.
echo You can now run SETUP_AND_START_WINDOWS.bat.
pause
exit /b 0
:exists
echo.
echo STOP: This new folder already contains a database.
echo No files were overwritten. Back it up before doing anything else.
pause
exit /b 1
:missing
echo.
echo Could not find bookme_platform.db in that folder.
echo Check the folder path and retry. Nothing was changed.
pause
exit /b 1
:failure
echo.
echo Copy failed. Nothing was deleted in the old folder.
pause
exit /b 1
