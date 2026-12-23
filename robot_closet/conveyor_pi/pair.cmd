@echo off
setlocal
cd /d "%~dp0"
"..\..\.venv\Scripts\python.exe" -X utf8 -B pair.py
if errorlevel 1 pause
