@echo off
setlocal
cd /d "%~dp0"
if not exist "local\ondo-closet\.git" (
  git clone --no-checkout --filter=blob:none https://github.com/DDunos/ondo-closet.git local\ondo-closet || exit /b 1
  git -C local\ondo-closet sparse-checkout set ai backend ondo-wardrobe || exit /b 1
  git -C local\ondo-closet checkout --detach 0594ca4a1008d5487c1ea6324e4e392a2d2e77f7 || exit /b 1
)
if not exist ".venv\Scripts\python.exe" "..\.venv\Scripts\python.exe" -m venv .venv --without-pip
if errorlevel 1 exit /b 1
"..\.venv\Scripts\python.exe" -m pip --python ".venv\Scripts\python.exe" install -r integrations\requirements.txt
exit /b %errorlevel%
