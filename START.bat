@echo off
setlocal
cd /d "%~dp0"
if not exist ".bot_runtime\Scripts\python.exe" goto setup_first
".bot_runtime\Scripts\python.exe" launch_bot.py --start
if not "%errorlevel%"=="0" goto failed
exit /b 0
:setup_first
echo Run SETUP_AND_START.bat once first.
:failed
pause
exit /b 1
