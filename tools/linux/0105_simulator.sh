#!/usr/bin/env bash
# RiverGuard - live MQTT simulator: every node cold-starts, then publishes until Ctrl+C.
# Extra options pass through, for example:
#   ./0105_simulator.sh --rate 20 --no-faults
#   ./0105_simulator.sh --legacy-topic --duration 600
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"

if ! $DOCKER network inspect riverguard-docker-network >/dev/null 2>&1; then
    echo "[simulate] ERROR: 'riverguard-docker-network' not found. Start the stack first."
    exit 1
fi

if ! $DOCKER ps --filter "name=^riverguard-eclipse$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-eclipse"; then
    echo "[simulate] ERROR: 'riverguard-eclipse' is not running. Aborting."
    exit 1
fi

mkdir -p "$CORE_DIR/data"
$DOCKER build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[simulate] ERROR: Build failed."; exit 1; }

$DOCKER run --rm -it \
    --network riverguard-docker-network \
    -e MQTT_BROKER=riverguard-eclipse \
    -e MQTT_PORT=1883 \
    -v "$CORE_DIR/data:/app/data" \
    riverguard-tools simulate "$@"
EXIT_CODE=$?

# 130 = stopped with Ctrl+C, which is the normal way to end it
if [[ "$EXIT_CODE" -ne 0 && "$EXIT_CODE" -ne 130 ]]; then
    echo "[simulate] FAILED with exit code $EXIT_CODE - see the output above."
    exit $EXIT_CODE
fi
exit 0
