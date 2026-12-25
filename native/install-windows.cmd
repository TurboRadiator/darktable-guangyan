@echo off
setlocal DisableDelayedExpansion
set "GY_BASE=%CONDA_PYTHON_EXE%"
if not exist "%GY_BASE%" set "GY_BASE=%USERPROFILE%\miniforge3\python.exe"
if not exist "%GY_BASE%" set "GY_BASE=%LOCALAPPDATA%\miniforge3\python.exe"
if not exist "%GY_BASE%" (
  echo Please install Miniforge3 x64 or run this script in Miniforge Prompt.
  set "GY_RESULT=1"
  goto done
)
"%GY_BASE%" -I -B -X utf8 "%~dp0setup.py" %*
set "GY_RESULT=%ERRORLEVEL%"
:done
if not defined CI if "%~1"=="" pause
exit /b %GY_RESULT%
