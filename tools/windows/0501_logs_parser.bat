@echo off
REM RiverGuard - stream live parser logs (Ctrl+C to stop).
docker ps -a --filter "name=riverguard-parser" --format "{{.Names}}" | find "riverguard-parser" >nul || (
    echo [parser-logs] riverguard-parser container not found.
    pause
    exit /b 1
)
echo [parser-logs] Streaming live logs (Ctrl+C to exit)...
docker logs -f --tail 100 riverguard-parser
exit /b 0
