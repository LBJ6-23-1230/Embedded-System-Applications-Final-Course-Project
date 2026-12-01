@echo off
setlocal
set "PYTHONUTF8=1"
set "python_exe=C:\Program Files\Python312\python.exe"
if not exist "%python_exe%" set "python_exe=python.exe"
if "%~1"=="" goto interactive
"%python_exe%" -B "%~dp0project.py" %*
exit /b %errorlevel%

:interactive
"%python_exe%" -B "%~dp0project.py" run
set "project_status=%errorlevel%"
if not "%project_status%"=="0" pause
exit /b %project_status%
