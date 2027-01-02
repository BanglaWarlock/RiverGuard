@echo off
REM RiverGuard - start MongoDB (official image, pinned).
set MONGO_DIR=%~dp0..\..\mongo

docker network create riverguard-docker-network 2>nul

docker start riverguard-mongo >nul 2>&1
if not errorlevel 1 goto wait_ready

echo [mongo] Creating the container...
docker run -d --name riverguard-mongo --restart unless-stopped ^
    --network riverguard-docker-network ^
    --label com.docker.compose.project=riverguard ^
    --label com.docker.compose.service=mongo ^
    -p 127.0.0.1:27017:27017 ^
    -v "%MONGO_DIR%\data:/data/db" ^
    mongo:7.0 || (echo [mongo] failed to create. & pause & exit /b 1)

:wait_ready
set /a tries=0
:pingloop
docker exec riverguard-mongo mongosh --quiet --eval "db.adminCommand('ping').ok" >nul 2>&1
if not errorlevel 1 goto ok
set /a tries+=1
if %tries% lss 10 (
    timeout /t 1 /nobreak >nul
    goto pingloop
)

:ok
echo [mongo] running. mongodb://localhost:27017 (host) / mongodb://riverguard-mongo:27017 (network)
echo [mongo] browse the data: 0302_explore_database.bat

REM Restart parser if it exists (recovers crashed/exited container or resets stale connections)
docker ps -a --filter "name=^riverguard-parser$" --format "{{.Names}}" | findstr /x "riverguard-parser" >nul
if not errorlevel 1 (
    echo [mongo] Restarting riverguard-parser...
    docker restart riverguard-parser >nul
)

exit /b 0
