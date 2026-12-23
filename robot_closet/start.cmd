@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%~dp0..\.venv\Scripts;%PATH%"
set "npm_config_cache=%~dp0..\.venv\.npm"
if not exist "..\.venv\Scripts\node.exe" goto :missing
if not exist "..\.venv\Scripts\python.exe" goto :missing
if not exist "backend\node_modules\express" call npm.cmd --prefix backend ci --ignore-scripts --no-audit --no-fund
if errorlevel 1 goto :fail
if not exist "web\node_modules\vite" call npm.cmd --prefix web ci --ignore-scripts --no-audit --no-fund
if errorlevel 1 goto :fail
if not exist "local\ondo-closet\ai\ondo_ai\service.py" call setup_ondo.cmd
if errorlevel 1 goto :fail
if not exist ".venv\Lib\site-packages\uvicorn" call setup_ondo.cmd
if errorlevel 1 goto :fail
if not defined JAVA_HOME if exist "%USERPROFILE%\anaconda3\envs\ondo-jdk21\Library\lib\jvm\bin\java.exe" set "JAVA_HOME=%USERPROFILE%\anaconda3\envs\ondo-jdk21\Library\lib\jvm"
if not exist "local\ondo-closet\backend\build\libs\app.jar" (
  pushd local\ondo-closet\backend
  call gradlew.bat --no-daemon bootJar
  if errorlevel 1 goto :fail
  popd
)
call npm.cmd --prefix web run build
if errorlevel 1 goto :fail
echo Press Q and Enter to quit.
if /i "%~1"=="check" (
  node.exe backend\src\server.js --open
) else if /i "%~1"=="lan" (
  node.exe --env-file=local/server.env backend\src\server.js --open --robodk
) else (
  node.exe backend\src\server.js --open --robodk
)
if errorlevel 1 goto :fail
exit /b 0
:missing
echo Check the project .venv folder.
:fail
pause
exit /b 1
