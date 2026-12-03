@echo off
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
python -c "import PIL, numpy" >nul 2>&1
if errorlevel 1 (
  echo Install the dependencies with: python -m pip install -r requirements.txt
  pause
  exit /b 1
)
python server.py
if errorlevel 1 pause

