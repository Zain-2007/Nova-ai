@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  if not exist ".venv\Scripts\python.exe" py -3.14 -m venv .venv
) else (
  if not exist ".venv\Scripts\python.exe" python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" exit /b 1
set "NOVA_PY=.venv\Scripts\python.exe"
"%NOVA_PY%" -m pip install -r requirements-dev.txt || exit /b 1
if exist "%ProgramFiles%\nodejs\npm.cmd" set "PATH=%ProgramFiles%\nodejs;%PATH%"
where npm.cmd >nul 2>nul || (echo Install Node.js 24 LTS or newer. & exit /b 1)
call npm.cmd --prefix frontend ci || exit /b 1
if not exist ".env" copy ".env.example" ".env" >nul
"%NOVA_PY%" -m scripts.init_db || exit /b 1
if "%~1"=="" exit /b 0
"%NOVA_PY%" scripts\download_models.py "%~1"

