@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo ATHAR is not set up yet. Run Setup-ATHAR.bat first.
  if not defined ATHAR_NO_PAUSE pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\athar_launcher.py start %*
if errorlevel 1 (
  if not defined ATHAR_NO_PAUSE pause
  exit /b 1
)