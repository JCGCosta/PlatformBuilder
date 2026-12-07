@echo off
rem Launcher: adds the bundled Node.js (if any) to PATH and starts the IDE with the venv's Python.
rem Import errors are shown and written to run.log first, because pythonw has no console and would fail silently.
rem No parentheses inside if-blocks on purpose: an unescaped closing parenthesis ends the block and aborts the script.
set "APP=%~dp0"
if exist "%APP%runtime\node\npm.cmd" set "PATH=%APP%runtime\node;%PATH%"

if not exist "%APP%.venv\Scripts\python.exe" goto noenv
cd /d "%APP%src"
"%APP%.venv\Scripts\python.exe" -c "import ui.main_window" >nul 2>"%APP%run.log"
if errorlevel 1 goto badimport

start "" "%APP%.venv\Scripts\pythonw.exe" "%APP%src\main.py"
exit /b 0

:noenv
echo The Python environment was not found in "%APP%.venv". Reinstall Platform Builder.
pause
exit /b 1

:badimport
echo Platform Builder could not start: a module failed to import. Details are in run.log:
type "%APP%run.log"
pause
exit /b 1
