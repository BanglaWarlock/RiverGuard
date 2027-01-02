@echo off
:: RiverGuard stops the stack.
cd /d "%~dp0..\.."

docker compose down --remove-orphans

:: Individual cleanup in case of standalone container creation
docker rm -f ^
    riverguard-api ^
    riverguard-parser ^
    riverguard-redis ^
    riverguard-reporter ^
    riverguard-eclipse ^
    riverguard-mongo >nul 2>&1

docker network rm riverguard-docker-network >nul 2>&1

exit /b 0
