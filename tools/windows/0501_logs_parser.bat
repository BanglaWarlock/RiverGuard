@echo off
docker ps --filter "name=riverguard-parser" --format "{{.Names}}" | find "riverguard-parser" >nul || (
    echo [parser-logs] riverguard-parser container not found.
    pause
    exit /b 1
)
echo [parser-logs] Streaming live logs (Ctrl+C to exit)...
docker logs -f --tail 100 riverguard-parser
pause
exit /b 0