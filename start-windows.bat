@echo off
REM Double-click to start Course Sniper on Windows.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul || (echo Python 3.10+ is required: https://www.python.org/downloads/ - tick "Add python.exe to PATH" & pause & exit /b 1)
if not exist .env copy .env.example .env >nul
if not exist .venv (echo First run: creating virtual environment... & %PY% -m venv .venv)
call .venv\Scripts\activate.bat
python -m pip install -q --upgrade pip >nul
python -m pip install -q -r backend\requirements.txt
if not exist frontend\dist\index.html (
  where npm >nul 2>nul && (pushd frontend & call npm install & call npm run build & popd) || echo frontend\dist missing and npm not found
)
cd backend
python run.py
pause
