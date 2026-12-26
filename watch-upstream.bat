@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
title pi-love upstream watcher

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found in PATH. Install Python 3.12+ and try again.
  pause
  exit /b 1
)

echo ============================================================
echo  pi-love upstream watcher
echo  watching: origin/master   interval: 60s   (pass args to change)
echo  reports : docs\v1\upstream-watch\  (gitignored, local only)
echo  stop    : keep this window open; Ctrl+C or close to stop
echo ============================================================
echo.
python scripts\watch_upstream.py %*
set "RC=%ERRORLEVEL%"
echo.
echo Watcher stopped (exit %RC%). Press any key to close.
pause
exit /b %RC%
