@echo off
REM RiverGuard - start the Redis server (Docker container), standalone.

docker network create riverguard-docker-network 2>nul

docker start riverguard-redis >nul 2>&1
if not errorlevel 1 goto ok

echo [redis] Creating the container...
docker run -d --name riverguard-redis --restart unless-stopped ^
    --network riverguard-docker-network ^
    --label com.docker.compose.project=riverguard ^
    --label com.docker.compose.service=redis ^
    -p 127.0.0.1:6379:6379 ^
    redis:alpine || (echo [redis] failed to create. & pause & exit /b 1)

:ok
echo [redis] running. localhost:6379 (host) / riverguard-redis:6379 (network)

exit /b 0
