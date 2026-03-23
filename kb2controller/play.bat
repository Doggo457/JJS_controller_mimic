@echo off
echo Starting KB2Controller...
echo.

:: Re-launch as admin if not already
net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

cd /d "%~dp0"
python kb2controller.py
pause
