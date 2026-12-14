@echo off
rem One-time setup. Safe to run again. Installs only inside this folder (.venv, dashboard\node_modules).
setlocal
cd /d "%~dp0"
title ATHAR setup

echo [1/5] Checking Python 3.12
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto :packages
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo.
  echo ERROR: Python 3.12 was not found. Install it from python.org, then run this file again.
  goto :failed
)
py -3.12 -m venv .venv || goto :failed

:packages
echo [2/5] Installing Python packages into .venv
"%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :failed

echo [3/5] Checking Node.js
where npm >nul 2>&1
if not errorlevel 1 goto :build
echo       Node.js is not installed. Adding a private copy inside .venv only.
"%PY%" -m pip install --disable-pip-version-check -q -r requirements-node.txt || goto :failed
set "PATH=%~dp0.venv\Scripts;%PATH%"

:build
echo [4/5] Building the dashboard
pushd dashboard
call npm ci --no-fund --no-audit || (popd & goto :failed)
call npm run build || (popd & goto :failed)
popd

echo [5/5] Creating the desktop shortcut
"%PY%" scripts\athar_launcher.py shortcut || goto :failed

echo.
echo Setup is complete. Double-click "ATHAR Command Center" on the desktop.
if not defined ATHAR_NO_PAUSE pause
exit /b 0

:failed
echo.
echo Setup did not finish. The message above says why.
if not defined ATHAR_NO_PAUSE pause
exit /b 1