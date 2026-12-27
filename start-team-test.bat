@echo off
setlocal
cd /d "%~dp0"
set "PORT=8001"
set "TMP_DIR=%~dp0.tmp"
set "DB=%TMP_DIR%\team-test.sqlite3"
set "APP_URL=http://127.0.0.1:%PORT%/"
set "LAB_URL=http://127.0.0.1:%PORT%/lab.html"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found in PATH. Install Python 3.12+ and try again.
  pause
  exit /b 1
)

powershell -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:8001/api/demo/users'; if($r.StatusCode -eq 200){exit 0} else {exit 1} } catch { exit 1 }"
if not errorlevel 1 (
  echo Team test server is already running on port %PORT%. Opening browser...
  if /i "%~1"=="fresh" echo [WARN] To reset the DB, close that server console window first, then run this script again.
  if not defined PI_LOVE_BAT_NO_OPEN start "" "%APP_URL%"
  if not defined PI_LOVE_BAT_NO_OPEN start "" "%LAB_URL%"
  exit /b 0
)

if not exist "%TMP_DIR%" mkdir "%TMP_DIR%"
if /i "%~1"=="fresh" (
  echo Removing the old team test database...
  if exist "%DB%" del /q "%DB%"
  if exist "%DB%-wal" del /q "%DB%-wal"
  if exist "%DB%-shm" del /q "%DB%-shm"
)

echo Starting team test server on port %PORT% with a temporary database...
echo Default database will NOT be touched. DB: %DB%
set "PI_LOVE_DB_PATH=%DB%"
set "PI_LOVE_PORT=%PORT%"
start "Intertwine team test server" cmd /k python v1\run.py

echo Waiting for the server to become ready...
powershell -NoProfile -Command "for($i=0;$i -lt 80;$i++){ try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:8001/api/demo/users'; if($r.StatusCode -eq 200){exit 0} } catch {}; Start-Sleep -Milliseconds 250 }; exit 1"
if errorlevel 1 (
  echo [WARN] Server did not respond in time. Check the "Intertwine team test server" window for errors.
  pause
) else (
  echo Server is ready.
)

if not defined PI_LOVE_BAT_NO_OPEN start "" "%APP_URL%"
if not defined PI_LOVE_BAT_NO_OPEN start "" "%LAB_URL%"
echo.
echo Main app : %APP_URL%
echo Admin lab: %LAB_URL%
echo Demo login: click "Lin Xia" on the login page, or use password pilove-demo-2026.
echo Fresh start: close the "Intertwine team test server" window, then run start-team-test.bat fresh
echo Keep the "Intertwine team test server" console window open; press Ctrl+C there to stop.
echo.
endlocal
