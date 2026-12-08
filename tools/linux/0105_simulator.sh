#!/usr/bin/env bash
# RiverGuard - run interactive multi-hop MQTT mesh simulator.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"

if ! docker network inspect riverguard-docker-network >/dev/null 2>&1; then
    echo "[simulate] ERROR: 'riverguard-docker-network' not found. Start the stack first."
    exit 1
fi

if ! docker ps --filter "name=^riverguard-eclipse$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-eclipse"; then
    echo "[simulate] ERROR: 'riverguard-eclipse' is not running. Aborting."
    exit 1
fi

mkdir -p "$CORE_DIR/data"
docker build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[simulate] ERROR: Build failed."; exit 1; }

docker run --rm -it \
    --network riverguard-docker-network \
    -e MQTT_BROKER=riverguard-eclipse \
    -e MQTT_PORT=1883 \
    -v "$CORE_DIR/data:/app/data" \
    riverguard-tools simulate --rate 3.0
