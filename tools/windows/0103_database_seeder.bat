@echo off
REM RiverGuard - seed a week of mesh, flood and routing history into MongoDB.
REM Extra options pass through, for example:
REM   0103_database_seeder.bat --regenerate     new random scenario first
REM   0103_database_seeder.bat --days 3 --speed 4
REM Closes by itself when everything worked. Pauses only when there is an error.
setlocal
set "CORE_DIR=%~dp0..\core"

docker network inspect riverguard-docker-network >nul 2>&1
if errorlevel 1 (
    echo [seed-db] ERROR: 'riverguard-docker-network' not found. Start the stack first.
    pause
    exit /b 1
)

docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | find "riverguard-mongo" >nul
if errorlevel 1 (
    echo [seed-db] ERROR: 'riverguard-mongo' is not running. Aborting.
    pause
    exit /b 1
)

if not exist "%CORE_DIR%\data" mkdir "%CORE_DIR%\data"
docker build -q -t riverguard-tools "%CORE_DIR%" >nul || (echo [seed-db] ERROR: Build failed. & pause & exit /b 1)

set PARSER_WAS_RUNNING=0
docker ps --filter "name=riverguard-parser" --filter "status=running" --format "{{.Names}}" | find "riverguard-parser" >nul
if not errorlevel 1 (
    set PARSER_WAS_RUNNING=1
    echo [seed-db] Stopping riverguard-parser...
    docker stop riverguard-parser >nul
)

docker run --rm ^
    --network riverguard-docker-network ^
    -e DB_URI=mongodb://riverguard-mongo:27017 ^
    -e DB_NAME=RiverGuard ^
    -e MQTT_BROKER=riverguard-eclipse ^
    -e MQTT_PORT=1883 ^
    -v "%CORE_DIR%\data:/app/data" ^
    riverguard-tools seed-db --days 7 --speed 2 %*
set "RC=%errorlevel%"

if "%PARSER_WAS_RUNNING%"=="1" (
    echo [seed-db] Restarting riverguard-parser...
    docker start riverguard-parser >nul
)

if not "%RC%"=="0" (
    echo [seed-db] FAILED with exit code %RC% - see the output above. If nodes already exist, run 0101_clear_seeded.bat first.
    pause
    exit /b %RC%
)
exit /b 0
