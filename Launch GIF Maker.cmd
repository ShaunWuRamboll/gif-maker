@echo off
setlocal
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Setup is required before launching GIF Maker. See README.md.
    pause
    exit /b 1
)
"%PYTHON%" "%~dp0app.py"
if errorlevel 1 (
    echo GIF Maker could not run. See the error above and the setup steps in README.md.
    pause
    exit /b 1
)
