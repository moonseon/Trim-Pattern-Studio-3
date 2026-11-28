@echo off
rem Same as run.bat but keeps a console window open to show error messages
setlocal EnableExtensions
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :no_env
".venv\Scripts\python.exe" "%CD%\app.py"
echo.
pause
exit /b 0

:no_env
echo [ERROR] Setup not done yet. Double-click run.bat first (it sets everything up).
pause
exit /b 1
