@echo off
REM RiverGuard - stream live API logs (Ctrl+C to stop).
docker ps -a --filter "name=riverguard-api" --format "{{.Names}}" | find "riverguard-api" >nul || (
    echo [api-logs] riverguard-api container not found.
    pause
    exit /b 1
)
echo [api-logs] Streaming live logs (Ctrl+C to exit)...
docker logs -f --tail 100 riverguard-api
exit /b 0
