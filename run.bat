@echo off
rem ============================================================
rem  Trim Pattern Studio - start
rem  First run: finds the installed Python, creates .venv in this
rem  folder and installs the libraries (internet needed once).
rem  Next runs: starts the program directly.
rem ============================================================
setlocal EnableExtensions
cd /d "%~dp0"
title Trim Pattern Studio

if not exist "%CD%\app.py" goto :no_app
if not exist "%CD%\.venv\setup_ok.txt" goto :setup
rem ---- already set up: reinstall only when requirements-desktop.txt changed (new version)
fc /b "%CD%\requirements-desktop.txt" "%CD%\.venv\requirements.installed" >nul 2>nul
if not errorlevel 1 goto :launch
echo New version detected: updating libraries ...
set "VPY=%CD%\.venv\Scripts\python.exe"
goto :install

:setup

echo ============================================================
echo  First run: setting up Trim Pattern Studio (one time only)
echo ============================================================
echo Folder : "%CD%"

rem ---- find an installed Python (py launcher, PATH, usual folders)
set "PYEXE="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYEXE=py -3"
if defined PYEXE goto :found
python -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYEXE=python"
if defined PYEXE goto :found
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do if exist "%%~fD\python.exe" set "PYEXE="%%~fD\python.exe""
if defined PYEXE goto :found
for /d %%D in ("%ProgramFiles%\Python3*") do if exist "%%~fD\python.exe" set "PYEXE="%%~fD\python.exe""
if defined PYEXE goto :found
for /d %%D in ("C:\Python3*") do if exist "%%~fD\python.exe" set "PYEXE="%%~fD\python.exe""
if defined PYEXE goto :found
goto :no_python

:found
echo Python : %PYEXE%
%PYEXE% --version
%PYEXE% -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)"
if errorlevel 1 goto :old_python
%PYEXE% -c "import tkinter" >nul 2>nul
if errorlevel 1 goto :no_tk

if exist "%CD%\.venv\Scripts\python.exe" goto :venv_ok
echo.
echo [1/3] Creating environment .venv ...
%PYEXE% -m venv "%CD%\.venv"
if errorlevel 1 goto :fail_venv

:venv_ok
set "VPY=%CD%\.venv\Scripts\python.exe"

:install
echo.
echo [2/3] Installing libraries - this can take several minutes ...
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r "%CD%\requirements-desktop.txt"
if errorlevel 1 goto :fail_pip
echo.
echo [3/3] Checking libraries ...
"%VPY%" -c "import OCP, igl, trimesh, shapely, embreex, matplotlib, tkinter, OpenGL, pyopengltk, pypdfium2, PIL; print('All libraries OK')"
if errorlevel 1 goto :fail_pip
echo ok> "%CD%\.venv\setup_ok.txt"
copy /y "%CD%\requirements-desktop.txt" "%CD%\.venv\requirements.installed" >nul
echo.
echo Setup finished. Starting the program ...

:launch
if not exist "%CD%\.venv\Scripts\pythonw.exe" goto :broken
start "" "%CD%\.venv\Scripts\pythonw.exe" "%CD%\app.py"
exit /b 0

:no_app
echo [ERROR] app.py not found in this folder.
echo Extract the whole ZIP first and keep the folder structure.
goto :fail

:no_python
echo [ERROR] No Python found. Install Python 3.12 from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" and "tcl/tk and IDLE".
goto :fail

:old_python
echo [ERROR] This Python is too old. Python 3.10 or newer is needed (3.12 recommended).
goto :fail

:no_tk
echo [ERROR] tkinter is missing in this Python.
echo Run the Python installer again, choose Modify and enable "tcl/tk and IDLE".
goto :fail

:fail_venv
echo [ERROR] Could not create the .venv environment.
goto :fail

:fail_pip
echo.
echo [ERROR] Library installation failed. See the messages above.
echo  - If a library has no version for your Python, install Python 3.12 and run again.
echo  - If it is a network / proxy error, ask IT for the pip proxy setting.
echo After fixing, delete the .venv folder and double-click run.bat again.
goto :fail

:broken
echo [ERROR] The .venv environment is incomplete. Delete the .venv folder and run again.
goto :fail

:fail
echo.
pause
exit /b 1
