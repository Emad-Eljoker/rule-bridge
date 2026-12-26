@echo off
setlocal
cd /d "%~dp0"
title RULE BRIDGE
chcp 65001 >nul 2>&1
set "PYTHONIOENCODING=utf-8"

echo.
echo  ============================================================
echo    RULE BRIDGE - one-click start
echo  ============================================================
echo.

rem ---------------------------------------------------------------- python
rem Try the py launcher first (installed by python.org), then python3, then python.
rem Reject the Microsoft Store alias, which opens the Store instead of running Python.
set "PY="
call :probe "py -3"
if not defined PY call :probe "python3"
if not defined PY call :probe "python"

if not defined PY goto nopython
echo  Python: %PY%
echo.

rem ---------------------------------------------------------------- venv
set "VPY=%CD%\.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo  First run: creating the environment, about 20 seconds ...
  %PY% -m venv "%CD%\.venv"
  if errorlevel 1 goto venvfail
  if not exist "%VPY%" goto venvfail
)

rem ---------------------------------------------------------------- deps
if not exist "%CD%\.venv\.ready" (
  echo  First run: downloading the libraries, about a minute ...
  echo  ^(needs internet just this once^)
  echo.
  "%VPY%" -m pip install --upgrade pip --quiet --disable-pip-version-check --retries 5 --timeout 60
  "%VPY%" -m pip install -r "%CD%\requirements.txt" --quiet --disable-pip-version-check --retries 5 --timeout 60
  if errorlevel 1 (
    echo.
    echo  The download did not finish. Trying one more time, slowly ...
    echo.
    "%VPY%" -m pip install -r "%CD%\requirements.txt" --disable-pip-version-check --retries 10 --timeout 90
    if errorlevel 1 goto pipfail
  )
  echo ok> "%CD%\.venv\.ready"
  echo  Libraries installed.
  echo.
)

rem ---------------------------------------------------------------- start
"%VPY%" "%CD%\winstart.py"
if errorlevel 1 goto runfail

echo.
echo  Keep the two windows titled RULE BRIDGE API and RULE BRIDGE UI open.
echo  Closing them stops the program.
echo.
pause
exit /b 0

rem ---------------------------------------------------------------- helpers
:probe
rem %1 = candidate command. Accept it only if it really runs Python 3.8+.
set "CAND=%~1"
set "BIN="
for /f "tokens=1" %%X in ("%CAND%") do set "BIN=%%X"
set "SKIP="
for /f "delims=" %%P in ('where %BIN% 2^>nul') do (
  echo %%P|findstr /I /C:"WindowsApps" >nul && set "SKIP=1"
  goto :probe_checked
)
:probe_checked
if defined SKIP exit /b
%CAND% -c "import sys;sys.exit(0 if sys.version_info>=(3,8) else 1)" >nul 2>&1
if not errorlevel 1 set "PY=%CAND%"
exit /b

:nopython
echo  Python was not found on this computer.
echo.
echo   1. Install Python 3.10 or newer from https://www.python.org/downloads/
echo   2. IMPORTANT: tick "Add python.exe to PATH" in the installer.
echo   3. Then double-click START-RULE-BRIDGE.bat again.
echo.
echo  If you already installed Python and still see this, uninstall the
echo  Microsoft Store version of Python, or install from python.org.
echo.
start "" https://www.python.org/downloads/
pause
exit /b 1

:venvfail
echo.
echo  Could not create the Python environment.
echo  Usually this means the Python installation is broken or is the
echo  Microsoft Store version. Install Python from python.org and try again.
echo.
pause
exit /b 1

:pipfail
echo.
echo  Could not download the libraries.
echo  Check the internet connection, then double-click this file again.
echo  It will continue from where it stopped.
echo.
pause
exit /b 1

:runfail
echo.
echo  The program did not start. The message above says why.
echo  The most common reason is that another program is using port 8000
echo  or port 8501. Close it and double-click this file again.
echo.
pause
exit /b 1
