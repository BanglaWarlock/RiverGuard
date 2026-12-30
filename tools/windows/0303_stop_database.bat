@echo off
REM RiverGuard - stop the mongo container. Data is kept; start it again with 0300_start_database.bat.
docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | find "riverguard-mongo" >nul
if errorlevel 1 (
    echo [mongo] riverguard-mongo is not running - nothing to stop.
    exit /b 0
)
docker stop riverguard-mongo >nul
if errorlevel 1 (
    echo [mongo] failed to stop riverguard-mongo - see the error above.
    pause
    exit /b 1
)
echo [mongo] stopped. Parser and API cannot store or read data until it is started again.
exit /b 0
