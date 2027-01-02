@echo off
REM RiverGuard - API container standalone (debugging; compose is the normal mode).
REM Already running? Stop it first with 0602_stop_api.bat.
set API_DIR=%~dp0..\..\api

docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | find "riverguard-mongo" >nul
if errorlevel 1 (
    echo [api] riverguard-mongo is not running - start it first.
    pause
    exit /b 1
)

docker ps --filter "name=riverguard-api" --filter "status=running" --format "{{.Names}}" | find "riverguard-api" >nul
if not errorlevel 1 (
    echo [api] riverguard-api is already running. Stop it first with 0602_stop_api.bat.
    pause
    exit /b 1
)

docker build -t riverguard-api "%API_DIR%" || (echo [api] build failed. & pause & exit /b 1)
docker rm -f riverguard-api >nul 2>&1

if not exist "%API_DIR%\web\maps" mkdir "%API_DIR%\web\maps"
docker run -d --name riverguard-api --restart unless-stopped --network riverguard-docker-network ^
    --label com.docker.compose.project=riverguard ^
    --label com.docker.compose.service=api ^
    --env-file "%API_DIR%\.env.docker" ^
    -p 8000:8000 ^
    -v "%API_DIR%\logs:/app/logs" ^
    -v "%API_DIR%\web\maps:/app/web/maps:ro" ^
    riverguard-api || (echo [api] run failed. & pause & exit /b 1)

echo [api] running. http://localhost:8000

exit /b 0
