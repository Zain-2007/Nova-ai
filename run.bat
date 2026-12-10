@echo off
setlocal
cd /d "%~dp0"
if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
if not exist ".venv\Scripts\python.exe" (echo Run setup.bat first. & exit /b 1)
".venv\Scripts\python.exe" scripts\run_local.py

