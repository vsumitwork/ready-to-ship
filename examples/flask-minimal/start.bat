@echo off
rem Start the Expenses example on http://127.0.0.1:5000
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo First run: setting up, about a minute...
  python -m venv .venv || goto :nopython
  .venv\Scripts\python -m pip install -q -r requirements.txt
)
if "%1"=="create-admin" (
  .venv\Scripts\python app.py create-admin
  pause
  exit /b
)
if "%1"=="test" (
  .venv\Scripts\python -m pytest -q
  pause
  exit /b
)
echo Open http://127.0.0.1:5000 - close this window to stop.
.venv\Scripts\python app.py
exit /b
:nopython
echo Python 3.10 or newer is needed: https://www.python.org/downloads/
pause
