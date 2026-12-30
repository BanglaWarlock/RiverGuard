@echo off
REM RiverGuard - DROP every collection in the database (the parser is stopped meanwhile).
REM The parser or the seeder re-creates them as time-series collections.
REM   0100_clear_database.bat --keep-collections   only empty the RiverGuard collections
REM Closes by itself when everything worked. Pauses only when there is an error.
setlocal
set "CORE_DIR=%~dp0..\core"

set /p CONFIRM=This will wipe the ENTIRE RiverGuard database. Type 'yes' to confirm: 
if /i not "%CONFIRM%"=="yes" (
    echo Cancelled.
    exit /b 0
)

docker network inspect riverguard-docker-network >nul 2>&1
if errorlevel 1 (
    echo [clear-all] ERROR: 'riverguard-docker-network' not found. Start the stack first.
    pause
    exit /b 1
)

docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | find "riverguard-mongo" >nul
if errorlevel 1 (
    echo [clear-all] ERROR: 'riverguard-mongo' is not running. Aborting.
    pause
    exit /b 1
)

if not exist "%CORE_DIR%\data" mkdir "%CORE_DIR%\data"
docker build -q -t riverguard-tools "%CORE_DIR%" >nul || (echo [clear-all] ERROR: Build failed. & pause & exit /b 1)

set PARSER_WAS_RUNNING=0
docker ps --filter "name=riverguard-parser" --filter "status=running" --format "{{.Names}}" | find "riverguard-parser" >nul
if not errorlevel 1 (
    set PARSER_WAS_RUNNING=1
    echo [clear-all] Stopping riverguard-parser...
    docker stop riverguard-parser >nul
)

docker run --rm ^
    --network riverguard-docker-network ^
    -e DB_URI=mongodb://riverguard-mongo:27017 ^
    -e DB_NAME=RiverGuard ^
    -e MQTT_BROKER=riverguard-eclipse ^
    -e MQTT_PORT=1883 ^
    -v "%CORE_DIR%\data:/app/data" ^
    riverguard-tools clear-db --mode all %*
set "RC=%errorlevel%"

if "%PARSER_WAS_RUNNING%"=="1" (
    echo [clear-all] Restarting riverguard-parser...
    docker start riverguard-parser >nul
)

if not "%RC%"=="0" (
    echo [clear-all] FAILED with exit code %RC% - see the output above.
    pause
    exit /b %RC%
)
exit /b 0
