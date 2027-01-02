#!/usr/bin/env bash
# RiverGuard - DROP every collection in the database (the parser is stopped meanwhile).
# The parser or the seeder re-creates them as time-series collections.
#   ./0100_clear_database.sh --keep-collections   only empty the RiverGuard collections
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"

read -r -p "This will wipe the ENTIRE RiverGuard database. Type 'yes' to confirm: " CONFIRM
if [[ "${CONFIRM,,}" != "yes" ]]; then
    echo "Cancelled."
    exit 0
fi

if ! $DOCKER network inspect riverguard-docker-network >/dev/null 2>&1; then
    echo "[clear-all] ERROR: 'riverguard-docker-network' not found. Start the stack first."
    exit 1
fi

if ! $DOCKER ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[clear-all] ERROR: 'riverguard-mongo' is not running. Aborting."
    exit 1
fi

mkdir -p "$CORE_DIR/data"
$DOCKER build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[clear-all] ERROR: Build failed."; exit 1; }

PARSER_WAS_RUNNING=0
if $DOCKER ps --filter "name=^riverguard-parser$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    PARSER_WAS_RUNNING=1
    echo "[clear-all] Stopping riverguard-parser..."
    $DOCKER stop riverguard-parser >/dev/null
fi

$DOCKER run --rm \
    --network riverguard-docker-network \
    -e DB_URI=mongodb://riverguard-mongo:27017 \
    -e DB_NAME=RiverGuard \
    -e MQTT_BROKER=riverguard-eclipse \
    -e MQTT_PORT=1883 \
    -v "$CORE_DIR/data:/app/data" \
    riverguard-tools clear-db --mode all "$@"
EXIT_CODE=$?

if [[ "$PARSER_WAS_RUNNING" -eq 1 ]]; then
    echo "[clear-all] Restarting riverguard-parser..."
    $DOCKER start riverguard-parser >/dev/null
fi

if [[ "$EXIT_CODE" -ne 0 ]]; then
    echo "[clear-all] FAILED with exit code $EXIT_CODE - see the output above."
fi
exit $EXIT_CODE
