@echo off
REM RiverGuard - stop the mqtt container. Data is kept; start it again with 0200_start_mqtt.bat.
docker ps --filter "name=riverguard-eclipse" --filter "status=running" --format "{{.Names}}" | find "riverguard-eclipse" >nul
if errorlevel 1 (
    echo [mqtt] riverguard-eclipse is not running - nothing to stop.
    exit /b 0
)
docker stop riverguard-eclipse >nul
if errorlevel 1 (
    echo [mqtt] failed to stop riverguard-eclipse - see the error above.
    pause
    exit /b 1
)
echo [mqtt] stopped. Nodes cannot reach the system until it is started again.
exit /b 0
