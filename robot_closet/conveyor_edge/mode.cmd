@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="physical" (
  echo Physical mode enables hardware control. Local button 1 starts each prepared trial.
  echo Network loss does not stop a local trial. Verify guards, cutoff and travel first.
  choice /C NY /D N /T 30 /M "Enable physical mode"
  if errorlevel 3 exit /b 1
  if not errorlevel 2 exit /b 1
)
..\..\.venv\Scripts\python.exe -X utf8 -B deploy.py "%~1"
