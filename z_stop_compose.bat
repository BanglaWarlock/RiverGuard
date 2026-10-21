@echo off
:: RiverGuard stop the stack.
cd /d "%~dp0"


:: Shut down the stack and remove the network
:: Natively remove all compose managed containers
docker compose down --remove-orphans

:: Individual cleaning in case of individual contianer creation
docker rm -f ^
    riverguard-api ^
    riverguard-parser ^
    riverguard-redis ^
    riverguard-eclipse ^
    riverguard-mongo >nul 2>&1

:: Remove the network
docker network rm riverguard-docker-network >nul 2>&1

exit /b 0
