@echo off
REM RiverGuard - parser container standalone (debugging; compose is the normal mode).
REM Already running? Stop it first with 0502_stop_parser.bat.
set PARSER_DIR=%~dp0..\..\parser

docker network create riverguard-docker-network 2>nul

docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | find "riverguard-mongo" >nul
if errorlevel 1 (
    echo [parser] riverguard-mongo is not running - start it first.
    pause
    exit /b 1
)

docker ps --filter "name=riverguard-eclipse" --filter "status=running" --format "{{.Names}}" | find "riverguard-eclipse" >nul
if errorlevel 1 (
    echo [parser] riverguard-eclipse is not running - start it first.
    pause
    exit /b 1
)

docker ps --filter "name=riverguard-parser" --filter "status=running" --format "{{.Names}}" | find "riverguard-parser" >nul
if not errorlevel 1 (
    echo [parser] riverguard-parser is already running. Stop it first with 0502_stop_parser.bat.
    pause
    exit /b 1
)

docker build -t riverguard-parser "%PARSER_DIR%" || (echo [parser] build failed. & pause & exit /b 1)
docker rm -f riverguard-parser >nul 2>&1

docker run -d --name riverguard-parser --restart unless-stopped --network riverguard-docker-network ^
    --label com.docker.compose.project=riverguard ^
    --label com.docker.compose.service=parser ^
    --env-file "%PARSER_DIR%\.env.docker" ^
    -v "%PARSER_DIR%\logs:/app/logs" ^
    riverguard-parser || (echo [parser] run failed. & pause & exit /b 1)

echo [parser] running. Logs: docker logs -f riverguard-parser

exit /b 0
