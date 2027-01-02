@echo off
REM RiverGuard - shared helper for the 08xx map scripts (not run by hand). Builds the tools image and runs
REM the map updater inside it with the right folders mounted. Pass the updater's options after the name.
chcp 65001 >nul
setlocal
set "CORE_DIR=%~dp0..\core"
set "MAPS_DIR=%~dp0..\..\api\web\maps"
if not exist "%CORE_DIR%\data" mkdir "%CORE_DIR%\data"
if not exist "%MAPS_DIR%" mkdir "%MAPS_DIR%"
docker build -q -t riverguard-tools "%CORE_DIR%" >nul || (echo [map] ERROR: the tools image could not be built. Is Docker running? & exit /b 1)
docker run --rm -it ^
    -v "%CORE_DIR%\data:/app/data" ^
    -v "%MAPS_DIR%:/maps" ^
    -e MAP_OUT=/maps ^
    -e MAP_BIN_DIR=/app/data/bin ^
    riverguard-tools update-map %*
set "RC=%errorlevel%"
if "%RC%"=="2" echo [map] No internet - the existing map was left as it was.
if "%RC%"=="1" echo [map] Stopped or failed - the existing map was left as it was.
exit /b %RC%
