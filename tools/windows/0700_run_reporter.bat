@echo off
REM RiverGuard - daily reporter container standalone (compose is the normal mode).
REM It runs all the time and emails one report per day. Already running? Stop it first with 0702_stop_reporter.bat.
set REP_DIR=%~dp0..\..\reporter

docker network create riverguard-docker-network >nul 2>&1

docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | find "riverguard-mongo" >nul
if errorlevel 1 (
    echo [reporter] riverguard-mongo is not running - start it first.
    pause
    exit /b 1
)

docker ps --filter "name=riverguard-reporter" --filter "status=running" --format "{{.Names}}" | find "riverguard-reporter" >nul
if not errorlevel 1 (
    echo [reporter] riverguard-reporter is already running. Stop it first with 0702_stop_reporter.bat.
    pause
    exit /b 1
)

docker build -t riverguard-reporter "%REP_DIR%" || (echo [reporter] build failed. & pause & exit /b 1)
docker rm -f riverguard-reporter >nul 2>&1

if not exist "%REP_DIR%\state" mkdir "%REP_DIR%\state"
docker run -d --name riverguard-reporter --restart unless-stopped --network riverguard-docker-network ^
    --label com.docker.compose.project=riverguard ^
    --label com.docker.compose.service=reporter ^
    --env-file "%REP_DIR%\.env.docker" ^
    -e DB_URI=mongodb://riverguard-mongo:27017 ^
    -e STATE_DIR=/app/state ^
    -v "%REP_DIR%\state:/app/state" ^
    riverguard-reporter || (echo [reporter] run failed. & pause & exit /b 1)

echo [reporter] running. Logs: 0701_logs_reporter.bat   Send now: 0703_reporter_send_now.bat

exit /b 0
