@echo off
REM RiverGuard - stop the api container. Data is kept; start it again with 0600_run_api.bat.
docker ps --filter "name=riverguard-api" --filter "status=running" --format "{{.Names}}" | find "riverguard-api" >nul
if errorlevel 1 (
    echo [api] riverguard-api is not running - nothing to stop.
    exit /b 0
)
docker stop riverguard-api >nul
if errorlevel 1 (
    echo [api] failed to stop riverguard-api - see the error above.
    pause
    exit /b 1
)
echo [api] stopped. The website and REST API are down until it is started again.
exit /b 0
