@echo off
setlocal
cd /d "%~dp0"
title Polaroid Generator

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    python -m venv .venv
    if errorlevel 1 goto :nopython
)

echo Checking dependencies...
".venv\Scripts\python.exe" -c "import PIL, PySide6, pillow_heif, numpy" >nul 2>&1
if errorlevel 1 (
    echo Installing dependencies - first run only, this can take a few minutes...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :error
)

echo Starting Polaroid Generator...
".venv\Scripts\python.exe" -c "import polaroid.ui.app"
if errorlevel 1 goto :error
start "" ".venv\Scripts\pythonw.exe" run.py %*
exit /b 0

:nopython
echo.
echo Could not create the virtual environment.
echo Make sure Python 3.10 or newer is installed and on PATH (python --version).
pause
exit /b 1

:error
echo.
echo Polaroid Generator failed to start - see the messages above.
pause
exit /b 1
