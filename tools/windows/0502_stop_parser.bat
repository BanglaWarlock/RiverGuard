@echo off
REM RiverGuard - stop the parser container. Data is kept; start it again with 0500_run_parser.bat.
docker ps --filter "name=riverguard-parser" --filter "status=running" --format "{{.Names}}" | find "riverguard-parser" >nul
if errorlevel 1 (
    echo [parser] riverguard-parser is not running - nothing to stop.
    exit /b 0
)
docker stop riverguard-parser >nul
if errorlevel 1 (
    echo [parser] failed to stop riverguard-parser - see the error above.
    pause
    exit /b 1
)
echo [parser] stopped. Incoming MQTT messages are not stored until it is started again.
exit /b 0
