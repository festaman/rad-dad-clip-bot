@echo off
setlocal
cd /d "%~dp0"
echo RAD DAD CLIP BOT 0.5 - FIRST SETUP
echo Keep this window open. First setup downloads packages and the voice model.
py -c "import sys; assert sys.version_info >= (3,9)" >nul 2>&1
if "%errorlevel%"=="0" goto use_py
python -c "import sys; assert sys.version_info >= (3,9)" >nul 2>&1
if "%errorlevel%"=="0" goto use_python
if exist ".venv\Scripts\python.exe" goto use_old_runtime
echo Python could not be started.
echo Install the Python install manager from https://www.python.org/downloads/
echo Reopen this folder and run SETUP_AND_START.bat again.
goto failed
:use_py
py launch_bot.py --setup
if not "%errorlevel%"=="0" goto failed
exit /b 0
:use_python
python launch_bot.py --setup
if not "%errorlevel%"=="0" goto failed
exit /b 0
:use_old_runtime
".venv\Scripts\python.exe" launch_bot.py --setup
if not "%errorlevel%"=="0" goto failed
exit /b 0
:failed
echo.
echo Setup or startup did not finish. Read the error above.
echo Open START_HERE.html for setup help.
pause
exit /b 1
