#!/usr/bin/env bash
# RiverGuard - rebuild the api container from the latest local code.
# Only the api is touched: MongoDB, Redis and the MQTT broker keep running.
# The image is built FIRST; if the build fails the running api is left alone.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/../.." || exit 1

echo "[api] building the new image (the running api is not touched yet)..."
if ! $DOCKER compose build api; then
    echo
    echo "[api] BUILD FAILED - see the error above. The running api was NOT touched."
    exit 1
fi

# A container started by the standalone 0600_run script has the same name; clear it so compose can take over.
$DOCKER rm -f riverguard-api >/dev/null 2>&1 || true

if ! $DOCKER compose up -d --no-deps api; then
    echo "[api] could not start - see above."
    exit 1
fi
echo "[api] rebuilt and running on the latest code. Logs: ./0601_logs_api.sh"
