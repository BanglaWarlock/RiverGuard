@echo off
REM RiverGuard - stop the redis container. Data is kept; start it again with 0400_start_redis.bat.
docker ps --filter "name=riverguard-redis" --filter "status=running" --format "{{.Names}}" | find "riverguard-redis" >nul
if errorlevel 1 (
    echo [redis] riverguard-redis is not running - nothing to stop.
    exit /b 0
)
docker stop riverguard-redis >nul
if errorlevel 1 (
    echo [redis] failed to stop riverguard-redis - see the error above.
    pause
    exit /b 1
)
echo [redis] stopped. Live updates pause (the API keeps running and resumes when Redis is back).
exit /b 0
