@echo off
title Post Tracker Server
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

echo =======================================
echo     Starting Post Tracker...
echo =======================================

if not exist ".venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment .venv not found!
    echo Please initialize the project according to README.
    pause
    exit /b
)

powershell -NoProfile -Command "try { $response = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/sources' -TimeoutSec 2; if ($response.status -eq 'success') { exit 0 } } catch {}; exit 1" > nul 2>&1
if not errorlevel 1 (
    echo [INFO] Post Tracker is already running.
    echo [INFO] Opening the existing server in your browser...
    start "" http://127.0.0.1:8000
    echo [INFO] This window did not start another server.
    pause
    exit /b 0
)

powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }" > nul 2>&1
if not errorlevel 1 (
    echo [ERROR] Port 8000 is already in use by another program.
    echo [ERROR] Close that program or change the port before starting Post Tracker.
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat
echo [INFO] Starting FastAPI server...
echo [INFO] Close this window to stop the server.
echo [INFO] Opening browser when the server is ready...
start "" powershell -NoProfile -WindowStyle Hidden -Command "$url = 'http://127.0.0.1:8000'; for ($i = 0; $i -lt 30; $i++) { try { $response = Invoke-RestMethod -Uri ($url + '/api/sources') -TimeoutSec 1; if ($response.status -eq 'success') { Start-Process $url; exit 0 } } catch {}; Start-Sleep -Milliseconds 500 }"
".venv\Scripts\python.exe" scripts\run_server.py --host 127.0.0.1 --port 8000

pause
