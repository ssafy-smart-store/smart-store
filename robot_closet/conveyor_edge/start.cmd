@echo off
setlocal
cd /d "%~dp0"
curl.exe -fsS --max-time 2 http://127.0.0.1:5261/admin -o NUL 2>NUL
if not errorlevel 1 (
  start "" "http://127.0.0.1:5261/admin#conveyor"
  exit /b 0
)
if not exist runtime\device.json (
  echo Run install.cmd first.
  pause
  exit /b 1
)
..\..\.venv\Scripts\node.exe build.mjs
if errorlevel 1 exit /b 1
..\..\.venv\Scripts\node.exe admin.mjs --open
if errorlevel 1 pause
