#!/usr/bin/env bash
# RiverGuard - seed a week of mesh, flood and routing history into MongoDB.
# Extra options pass through, for example:
#   ./0103_database_seeder.sh --regenerate        new random scenario first
#   ./0103_database_seeder.sh --days 3 --speed 4
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"

if ! $DOCKER network inspect riverguard-docker-network >/dev/null 2>&1; then
    echo "[seed-db] ERROR: 'riverguard-docker-network' not found. Start the stack first."
    exit 1
fi

if ! $DOCKER ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[seed-db] ERROR: 'riverguard-mongo' is not running. Aborting."
    exit 1
fi

mkdir -p "$CORE_DIR/data"
$DOCKER build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[seed-db] ERROR: Build failed."; exit 1; }

PARSER_WAS_RUNNING=0
if $DOCKER ps --filter "name=^riverguard-parser$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    PARSER_WAS_RUNNING=1
    echo "[seed-db] Stopping riverguard-parser..."
    $DOCKER stop riverguard-parser >/dev/null
fi

$DOCKER run --rm \
    --network riverguard-docker-network \
    -e DB_URI=mongodb://riverguard-mongo:27017 \
    -e DB_NAME=RiverGuard \
    -e MQTT_BROKER=riverguard-eclipse \
    -e MQTT_PORT=1883 \
    -v "$CORE_DIR/data:/app/data" \
    riverguard-tools seed-db --days 7 --speed 2 "$@"
EXIT_CODE=$?

if [[ "$PARSER_WAS_RUNNING" -eq 1 ]]; then
    echo "[seed-db] Restarting riverguard-parser..."
    $DOCKER start riverguard-parser >/dev/null
fi

if [[ "$EXIT_CODE" -ne 0 ]]; then
    echo "[seed-db] FAILED with exit code $EXIT_CODE - see the output above. If nodes already exist, run ./0101_clear_seeded.sh first."
fi
exit $EXIT_CODE
