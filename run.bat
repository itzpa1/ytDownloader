@echo off
setlocal EnableDelayedExpansion
title ytDownloader - Local YouTube Downloader & Audio Converter
cd /d "%~dp0"

echo.
echo ========================================================
echo   ytDownloader - Environment Check
echo ========================================================
echo.

:: 1. Check Python
python --version >nul 2>&1
if not errorlevel 1 goto :python_ok

echo [MISSING] Python is not installed or not in PATH.
where winget >nul 2>&1
if errorlevel 1 goto :no_python

choice /C YN /M "Install Python 3.12 automatically via winget?"
if errorlevel 2 goto :no_python

echo Installing Python 3.12...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
call :refresh_path
python --version >nul 2>&1
if not errorlevel 1 goto :python_ok

echo.
echo Python was installed. Please close this window and run run.bat again.
pause
exit /b 0

:no_python
echo Please install Python 3.10+ from https://www.python.org/downloads/
echo Make sure to check "Add Python to PATH" during installation.
pause
exit /b 1

:python_ok
for /f "delims=" %%v in ('python --version 2^>^&1') do echo [OK] %%v

:: 2. Check FFmpeg
set "FFMPEG_OK=0"
ffmpeg -version >nul 2>&1
if not errorlevel 1 set "FFMPEG_OK=1"
if "!FFMPEG_OK!"=="0" (
    for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*") do (
        if exist "%%D\*\bin\ffmpeg.exe" set "FFMPEG_OK=1"
    )
)

if "!FFMPEG_OK!"=="1" (
    echo [OK] FFmpeg detected
    goto :check_packages
)

echo [MISSING] FFmpeg is not installed.
where winget >nul 2>&1
if errorlevel 1 (
    echo [WARN] winget not found. Install FFmpeg manually from https://www.gyan.dev/ffmpeg/builds/
    goto :check_packages
)

choice /C YN /M "Install FFmpeg via winget?"
if errorlevel 2 (
    echo [WARN] Continuing without FFmpeg. HD merging and audio conversion will not work.
    goto :check_packages
)

echo Installing FFmpeg...
winget install -e --id Gyan.FFmpeg.Essentials --accept-package-agreements --accept-source-agreements
call :refresh_path

:check_packages
:: 3. Check Python packages
python -c "import yt_dlp, fastapi, uvicorn, python_multipart" >nul 2>&1
if not errorlevel 1 (
    echo [OK] Python packages ^(yt-dlp, fastapi, uvicorn, python-multipart^)
    goto :create_shortcut
)

echo [MISSING] Required Python packages: yt-dlp, fastapi, uvicorn, python-multipart.
choice /C YN /M "Install required packages from requirements.txt?"
if errorlevel 2 (
    echo Cannot start without required Python packages.
    pause
    exit /b 1
)

echo Installing Python packages...
python -m pip install --upgrade pip >nul 2>&1
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo Failed to install Python packages.
    pause
    exit /b 1
)

:create_shortcut
:: 4. Create Desktop shortcut on first run
powershell -NoProfile -Command "$desk = [Environment]::GetFolderPath('Desktop'); $lnk = Join-Path $desk 'ytDownloader.lnk'; if (-not (Test-Path $lnk)) { $ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut($lnk); $s.TargetPath = '%~dp0run.bat'; $s.WorkingDirectory = '%~dp0'; if (Test-Path '%~dp0icon.ico') { $s.IconLocation = '%~dp0icon.ico' }; $s.Description = 'ytDownloader Local Web UI'; $s.Save(); Write-Host '[OK] Desktop shortcut created' }"

echo.
echo Starting server at http://127.0.0.1:8000 ...
echo Press Ctrl+C to stop the server.
echo.

:: Open browser after short delay
start /b cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8000"
python main.py
pause
exit /b 0

:refresh_path
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%P"
exit /b 0
