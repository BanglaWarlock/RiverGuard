#!/usr/bin/env bash
# RiverGuard - shared helper for the 08xx map scripts (not run by hand). Builds the tools image and runs the map
# updater inside it with the right folders mounted. Pass the updater's options after the name.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"
MAPS_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/api/web/maps"
mkdir -p "$CORE_DIR/data" "$MAPS_DIR"
$DOCKER build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[map] ERROR: the tools image could not be built. Is Docker running (sudo?)"; exit 1; }
TTY_FLAG=""; [ -t 0 ] && TTY_FLAG="-it"
$DOCKER run --rm $TTY_FLAG \
    -v "$CORE_DIR/data:/app/data" \
    -v "$MAPS_DIR:/maps" \
    -e MAP_OUT=/maps \
    -e MAP_BIN_DIR=/app/data/bin \
    riverguard-tools update-map "$@"
RC=$?
[ $RC -eq 2 ] && echo "[map] No internet - the existing map was left as it was."
[ $RC -eq 1 ] && echo "[map] Stopped or failed - the existing map was left as it was."
exit $RC
