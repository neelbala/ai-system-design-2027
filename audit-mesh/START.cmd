@echo off
cd /d "%~dp0"
if exist ".venv\ready2.txt" goto run
echo Setting up. This needs the internet and can take a minute.
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if not exist ".venv\Scripts\python.exe" (
  echo Python 3.11 or newer was not found. Install it from python.org, then run this again.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Setup failed. Check your internet connection, then run this again.
  pause
  exit /b 1
)
echo ok> ".venv\ready2.txt"
:run
".venv\Scripts\python.exe" run.py %*
pause
