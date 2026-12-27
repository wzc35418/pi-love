@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found in PATH. Install Python 3.12+ and try again.
  pause
  exit /b 1
)

if not exist ".tmp" mkdir ".tmp"
echo Running the independent v1 QA gate: 40 tests + 21 live checks...
echo This uses temporary DBs and temporary ports; the default database is NOT touched.
echo.
python scripts\verify_v1.py --json .tmp\v1.1-qa-summary.json
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
  echo RESULT: PASS
) else (
  echo RESULT: FAIL, exit code %RC%
)
echo.
pause
exit /b %RC%
