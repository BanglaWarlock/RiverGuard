@echo off
REM RiverGuard - stop the reporter container. No reports are sent while it is stopped; when it starts again it
REM sends the days it missed (up to 7). Start it with 0700_run_reporter.bat (or compose).
docker ps --filter "name=riverguard-reporter" --filter "status=running" --format "{{.Names}}" | find "riverguard-reporter" >nul
if errorlevel 1 (
    echo [reporter] riverguard-reporter is not running - nothing to stop.
    pause
    exit /b 0
)
docker stop riverguard-reporter >nul || (echo [reporter] failed to stop riverguard-reporter. & pause & exit /b 1)
echo [reporter] stopped.
pause
exit /b 0
