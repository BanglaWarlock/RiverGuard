#!/usr/bin/env bash
# RiverGuard - start the MQTT broker (Eclipse Mosquitto), standalone.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MQTT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/mqtt"

$DOCKER network create riverguard-docker-network >/dev/null 2>&1 || true

if ! $DOCKER start riverguard-eclipse >/dev/null 2>&1; then
    echo "[mqtt] Creating the container..."
    $DOCKER run -d --name riverguard-eclipse --restart unless-stopped \
        --network riverguard-docker-network \
        --label com.docker.compose.project=riverguard \
        --label com.docker.compose.service=riverguard-eclipse \
        -p 1883:1883 \
        -v "$MQTT_DIR/conf:/mosquitto/config" \
        -v "$MQTT_DIR/data:/mosquitto/data" \
        -v "$MQTT_DIR/log:/mosquitto/log" \
        eclipse-mosquitto:latest || { echo "[mqtt] failed to create."; exit 1; }
fi

echo "[mqtt] running. localhost:1883 (host) / riverguard-eclipse:1883 (network)"
