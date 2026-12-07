#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

docker network inspect riverguard-docker-network >/dev/null 2>&1 || {
    echo "[simulate] ERROR: 'riverguard-docker-network' not found. Start the stack first."
    exit 1
}

docker ps --filter "name=riverguard-eclipse" --filter "status=running" --format "{{.Names}}" | grep -q "^riverguard-eclipse$" || {
    echo "[simulate] ERROR: 'riverguard-eclipse' is not running. Aborting."
    exit 1
}

mkdir -p "$(pwd)/data"
docker build -q -t riverguard-tools . >/dev/null

docker run --rm -it \
    --network riverguard-docker-network \
    -e MQTT_BROKER=riverguard-eclipse \
    -e MQTT_PORT=1883 \
    -v "$(pwd)/data:/app/data" \
    riverguard-tools simulate --rate 3.0