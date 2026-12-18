@echo off
setlocal
cd /d "%~dp0"
echo Starting NIFTY paper trader with automatic code reload...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_paper.ps1" -Reload
if errorlevel 1 (
    echo.
    echo Project startup failed. Read the error above, then press any key to close.
    pause >nul
    exit /b 1
)
endlocal
