@echo off
REM RiverGuard - daily report task, run by Task Scheduler (headless, no pause).
REM Program: cmd.exe  Arguments: /c "C:\...\RiverGuard\tools\windows\0700_reporter_oneshot.bat"
set REP_DIR=%~dp0..\..\reporter
set LOG=%REP_DIR%\reporter_task.log
echo ===== %date% %time% ===== >> "%LOG%"

docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | find "riverguard-mongo" >nul
if errorlevel 1 (
    echo [reporter] riverguard-mongo is not running - compose stack down? >> "%LOG%"
    exit /b 1
)

docker build -t riverguard-reporter "%REP_DIR%" >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [reporter] image build FAILED - stale image not run, nothing sent. >> "%LOG%"
    exit /b 1
)

docker run --rm ^
    --network riverguard-docker-network ^
    -e DB_URI=mongodb://riverguard-mongo:27017 ^
    --env-file "%REP_DIR%\.env.docker" ^
    -v "%REP_DIR%\state:/app/state" ^
    riverguard-reporter >> "%LOG%" 2>&1

exit /b %errorlevel%
