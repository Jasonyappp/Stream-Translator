@echo off
cd /d "%~dp0"
echo [1/3] Creating virtual environment .venv ...
python -m venv .venv
if errorlevel 1 (
  echo Python not found. Install Python 3.10+ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
echo [2/3] Installing packages ...
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 (
  echo Install failed.
  pause
  exit /b 1
)
echo [3/3] Preparing config file ...
if not exist .env copy .env.example .env >nul
echo.
echo Done! Open .env with Notepad, fill in GROQ_API_KEY, then double-click start.bat
pause
