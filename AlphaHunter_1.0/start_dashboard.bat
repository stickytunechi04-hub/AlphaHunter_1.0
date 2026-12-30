@echo off
REM ==========================================
REM  AlphaHunter dashboard (Windows)
REM  Double-click: opens the dashboard in your browser.
REM  The bot itself runs separately (start_alphahunter.bat).
REM ==========================================
title AlphaHunter dashboard
cd /d "%~dp0"

set "PY=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0..\.venv\Scripts\python.exe" set "PY=%~dp0..\.venv\Scripts\python.exe"

"%PY%" main.py --dashboard
pause
