@echo off
rem Launcher: adds the bundled Node.js (if any) to PATH and starts the IDE with the venv's Python.
set "APP=%~dp0"
if exist "%APP%runtime\node\npm.cmd" set "PATH=%APP%runtime\node;%PATH%"
cd /d "%APP%src"
start "" "%APP%.venv\Scripts\pythonw.exe" "%APP%src\main.py"
