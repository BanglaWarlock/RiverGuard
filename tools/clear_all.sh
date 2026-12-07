#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

read -rp "This will wipe the ENTIRE RiverGuard database. Type 'yes' to confirm: " CONFIRM
if [[ "${CONFIRM,,}" != "yes" ]]; then
    echo "Cancelled."
    exit 0
fi

docker network inspect riverguard-docker-network >/dev/null 2>&1 || {
    echo "[clear-all] ERROR: 'riverguard-docker-network' not found. Start the stack first."
    exit 1
}

docker ps --filter "name=riverguard-mongo" --filter "status=running" --format "{{.Names}}" | grep -q "^riverguard-mongo$" || {
    echo "[clear-all] ERROR: 'riverguard-mongo' is not running. Aborting."
    exit 1
}

mkdir -p "$(pwd)/data"
docker build -q -t riverguard-tools . >/dev/null

PARSER_WAS_RUNNING=0
restart_parser() {
    if [ "$PARSER_WAS_RUNNING" -eq 1 ]; then
        echo "[clear-all] Restarting riverguard-parser (indexes recreated)..."
        docker start riverguard-parser >/dev/null
    fi
}
trap restart_parser EXIT

if docker ps --filter "name=riverguard-parser" --filter "status=running" --format "{{.Names}}" | grep -q "^riverguard-parser$"; then
    PARSER_WAS_RUNNING=1
    echo "[clear-all] Stopping riverguard-parser..."
    docker stop riverguard-parser >/dev/null
fi

docker run --rm \
    --network riverguard-docker-network \
    -e DB_URI=mongodb://riverguard-mongo:27017 \
    -e DB_NAME=RiverGuard \
    -e MQTT_BROKER=riverguard-eclipse \
    -e MQTT_PORT=1883 \
    -v "$(pwd)/data:/app/data" \
    riverguard-tools clear-db --mode all