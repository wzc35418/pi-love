@echo off
setlocal
cd /d "%~dp0"
set "PORT=8000"
set "OPEN_LAB=0"
if /i "%~1"=="lab" set "OPEN_LAB=1"
if "%OPEN_LAB%"=="1" (
  set "APP_URL=http://127.0.0.1:%PORT%/lab.html"
) else (
  set "APP_URL=http://127.0.0.1:%PORT%/"
)

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found in PATH. Install Python 3.12+ and try again.
  pause
  exit /b 1
)

powershell -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:8000/api/demo/users'; if($r.StatusCode -eq 200){exit 0} else {exit 1} } catch { exit 1 }"
if not errorlevel 1 (
  echo Intertwine is already running on port %PORT%. Opening browser...
  if not defined PI_LOVE_BAT_NO_OPEN start "" "%APP_URL%"
  exit /b 0
)

echo Starting Intertwine v1 on port %PORT% with the default database...
set "PI_LOVE_PORT=%PORT%"
start "Intertwine v1 server" cmd /k python v1\run.py

echo Waiting for the server to become ready...
powershell -NoProfile -Command "for($i=0;$i -lt 80;$i++){ try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:8000/api/demo/users'; if($r.StatusCode -eq 200){exit 0} } catch {}; Start-Sleep -Milliseconds 250 }; exit 1"
if errorlevel 1 (
  echo [WARN] Server did not respond in time. Check the "Intertwine v1 server" window for errors.
  pause
) else (
  echo Server is ready.
)

if not defined PI_LOVE_BAT_NO_OPEN start "" "%APP_URL%"
echo.
echo Main app : http://127.0.0.1:%PORT%/
echo Admin lab: http://127.0.0.1:%PORT%/lab.html
echo Demo login: click "Lin Xia" on the login page, or use password pilove-demo-2026.
echo Keep the "Intertwine v1 server" console window open; press Ctrl+C there to stop.
echo.
endlocal
