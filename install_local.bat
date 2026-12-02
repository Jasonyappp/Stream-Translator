@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Please run install.bat first.
  pause
  exit /b 1
)
echo Installing local speech recognition (about 1-2 GB download, please wait) ...
.venv\Scripts\python -m pip install -r requirements-local.txt
if errorlevel 1 (
  echo Install failed.
  pause
  exit /b 1
)
set PYTHONIOENCODING=utf-8
.venv\Scripts\python tools\setup_local.py small
pause
