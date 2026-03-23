@echo off
:: Re-launch as admin if not already
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting admin privileges...
    powershell -Command "Start-Process cmd.exe -ArgumentList '/k \"%~f0\"' -Verb RunAs"
    exit /b
)

cd /d "%~dp0"

echo ============================================
echo   KB2Controller - Install Dependencies
echo ============================================
echo.

echo [1/3] Installing Python packages...
pip install vgamepad interception-python pywin32
echo.

echo [2/3] Checking ViGEmBus driver...
powershell -Command "if (Get-PnpDevice -FriendlyName '*ViGEm*' -ErrorAction SilentlyContinue) { Write-Host 'ViGEmBus driver installed.' } else { Write-Host '============================================'; Write-Host '  ViGEmBus NOT detected!'; Write-Host '  Download and install from:'; Write-Host '  https://github.com/nefarius/ViGEmBus/releases'; Write-Host '  Then reboot.'; Write-Host '============================================' }"
echo.

echo [3/3] Installing Interception driver...
:: Check if driver is actually loaded in Windows
powershell -Command "if (Get-Service -Name 'keyboard' -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if %errorlevel% equ 0 (
    echo Interception driver already installed.
    goto done
)

echo Downloading Interception driver...
powershell -Command "Invoke-WebRequest -Uri 'https://github.com/oblitum/Interception/releases/download/v1.0.1/Interception.zip' -OutFile 'Interception.zip'"

if not exist "Interception.zip" (
    echo FAILED to download Interception.zip
    echo Download manually from: https://github.com/oblitum/Interception/releases
    goto done
)

echo Extracting...
powershell -Command "Expand-Archive -Path 'Interception.zip' -DestinationPath 'interception_tmp' -Force"

:: List what we got so we can find the right installer
echo Contents:
powershell -Command "Get-ChildItem -Path 'interception_tmp' -Recurse -Filter 'install-interception.exe' | ForEach-Object { $_.FullName }"

:: Try common paths - command line installer first, then x64, then any match
set "INSTALLER="
for %%p in (
    "interception_tmp\Interception\command line installer\install-interception.exe"
    "interception_tmp\command line installer\install-interception.exe"
    "interception_tmp\Interception\samples\x64\install-interception.exe"
    "interception_tmp\Interception\x64\install-interception.exe"
) do (
    if exist %%p if not defined INSTALLER set "INSTALLER=%%~p"
)

:: Fallback: search for any match
if not defined INSTALLER (
    pushd interception_tmp
    for /r %%f in (install-interception.exe) do if not defined INSTALLER set "INSTALLER=%%f"
    popd
)

if not defined INSTALLER (
    echo Could not find install-interception.exe in the archive!
    echo Extract manually and run: install-interception.exe /install
    goto cleanup
)

echo Using: %INSTALLER%
echo Installing driver...
start /wait "" "%INSTALLER%" /install

:: Mark as installed
echo installed > "interception_installed"

:cleanup
echo Cleaning up...
if exist "Interception.zip" del "Interception.zip"
if exist "interception_tmp" rmdir /s /q "interception_tmp"

:done
echo.
echo ============================================
echo   Installation complete!
echo.
echo   If this is your first time installing the
echo   Interception driver, you MUST REBOOT now.
echo ============================================
echo.
set /p REBOOT="Reboot now? (y/n): "
if /i "%REBOOT%"=="y" shutdown /r /t 5 /c "Rebooting for Interception driver..."
pause
