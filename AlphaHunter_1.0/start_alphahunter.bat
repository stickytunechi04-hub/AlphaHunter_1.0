@echo off
REM ==========================================
REM  AlphaHunter launcher (Windows)
REM  Double-click to start live watch.
REM  Restarts automatically if the bot stops.
REM  Put a shortcut in shell:startup to start with Windows.
REM ==========================================
title AlphaHunter
cd /d "%~dp0"

set "PY=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0..\.venv\Scripts\python.exe" set "PY=%~dp0..\.venv\Scripts\python.exe"

"%PY%" -c "import requests" 2>nul || (
    echo Installing requirements...
    "%PY%" -m pip install -r requirements.txt
)

:loop
echo.
echo ==== Starting AlphaHunter (%date% %time%) ====
"%PY%" main.py --watch
if "%errorlevel%"=="3" goto already
echo.
echo AlphaHunter stopped. Restarting in 15 seconds... (close this window to quit)
timeout /t 15 /nobreak >nul
goto loop

:already
echo.
echo Another AlphaHunter window is already running - this one will not start.
echo Press any key to close.
pause >nul
