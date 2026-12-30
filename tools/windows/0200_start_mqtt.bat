@echo off
REM RiverGuard - start the MQTT broker (Eclipse Mosquitto), standalone.
set MQTT_DIR=%~dp0..\..\mqtt

docker network create riverguard-docker-network 2>nul

docker start riverguard-eclipse >nul 2>&1
if not errorlevel 1 goto ok

echo [mqtt] Creating the container...
docker run -d --name riverguard-eclipse --restart unless-stopped ^
    --network riverguard-docker-network ^
    --label com.docker.compose.project=riverguard ^
    --label com.docker.compose.service=riverguard-eclipse ^
    -p 1883:1883 ^
    -v "%MQTT_DIR%\conf:/mosquitto/config" ^
    -v "%MQTT_DIR%\data:/mosquitto/data" ^
    -v "%MQTT_DIR%\log:/mosquitto/log" ^
    eclipse-mosquitto:latest || (echo [mqtt] failed to create. & pause & exit /b 1)

:ok
echo [mqtt] running. localhost:1883 (host) / riverguard-eclipse:1883 (network)

exit /b 0
