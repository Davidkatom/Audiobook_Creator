@echo off
setlocal

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Python environment was not found at .venv\Scripts\python.exe
  echo Run the environment setup first, then try again.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m audiobook_creator.web --port 8765

echo.
echo Audiobook Creator server stopped.
pause
