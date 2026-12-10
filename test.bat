@echo off
setlocal
cd /d "%~dp0"
if exist "%ProgramFiles%\nodejs\npm.cmd" set "PATH=%ProgramFiles%\nodejs;%PATH%"
set "NOVA_PY=.venv\Scripts\python.exe"
set "NOVA_FAILED=0"
if not exist "%NOVA_PY%" (echo Run setup.bat first. & exit /b 1)
"%NOVA_PY%" -m pytest backend\tests -q || set "NOVA_FAILED=1"
"%NOVA_PY%" -m bandit -r backend\app scripts || set "NOVA_FAILED=1"
"%NOVA_PY%" -m pip_audit -r requirements.txt || set "NOVA_FAILED=1"
call npm.cmd --prefix frontend audit || set "NOVA_FAILED=1"
call npm.cmd --prefix frontend run build || set "NOVA_FAILED=1"
call npm.cmd --prefix frontend run test:browser --if-present || set "NOVA_FAILED=1"
exit /b %NOVA_FAILED%

