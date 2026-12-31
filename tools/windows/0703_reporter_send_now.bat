@echo off
REM RiverGuard - send reports from the running reporter container, outside the daily schedule.
REM   0703_reporter_send_now.bat                 send every day that is due now (normally nothing)
REM   0703_reporter_send_now.bat 2026-10-13      re-send ONE day (state is not changed)
REM   0703_reporter_send_now.bat --check         check the settings and the database, send nothing
docker ps --filter "name=riverguard-reporter" --filter "status=running" --format "{{.Names}}" | find "riverguard-reporter" >nul
if errorlevel 1 (
    echo [reporter] riverguard-reporter is not running - start it first.
    pause
    exit /b 1
)
if "%~1"=="" (
    docker exec riverguard-reporter python reporter.py --once
) else if "%~1"=="--check" (
    docker exec riverguard-reporter python reporter.py --check
) else (
    docker exec riverguard-reporter python reporter.py --day %~1
)
pause
exit /b %errorlevel%
