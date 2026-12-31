@echo off
REM RiverGuard - stream live reporter logs (Ctrl+C to stop).
docker ps -a --filter "name=riverguard-reporter" --format "{{.Names}}" | find "riverguard-reporter" >nul || (
    echo [reporter-logs] riverguard-reporter container not found.
    pause
    exit /b 1
)
echo [reporter-logs] Streaming live logs (Ctrl+C to exit)...
docker logs -f --tail 100 riverguard-reporter
exit /b 0
