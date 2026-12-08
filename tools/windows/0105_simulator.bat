@echo off
setlocal
set CORE_DIR=%~dp0..\core

docker network inspect riverguard-docker-network >nul 2>&1
if errorlevel 1 (
    echo [simulate] ERROR: 'riverguard-docker-network' not found. Start the stack first.
    pause
    exit /b 1
)

docker ps --filter "name=riverguard-eclipse" --filter "status=running" --format "{{.Names}}" | find "riverguard-eclipse" >nul
if errorlevel 1 (
    echo [simulate] ERROR: 'riverguard-eclipse' is not running. Aborting.
    pause
    exit /b 1
)

if not exist "%CORE_DIR%\data" mkdir "%CORE_DIR%\data"
docker build -q -t riverguard-tools "%CORE_DIR%" >nul || (echo [simulate] ERROR: Build failed. & pause & exit /b 1)

docker run --rm -it ^
    --network riverguard-docker-network ^
    -e MQTT_BROKER=riverguard-eclipse ^
    -e MQTT_PORT=1883 ^
    -v "%CORE_DIR%\data:/app/data" ^
    riverguard-tools simulate --rate 3.0

pause
exit /b 0