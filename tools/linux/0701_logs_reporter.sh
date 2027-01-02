#!/usr/bin/env bash
# RiverGuard - stream live reporter container logs.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps -a --filter "name=^riverguard-reporter$" --format "{{.Names}}" | grep -qx "riverguard-reporter"; then
    echo "[reporter-logs] riverguard-reporter container not found."
    exit 1
fi
echo "[reporter-logs] Streaming live logs (Ctrl+C to exit)..."
$DOCKER logs -f --tail 100 riverguard-reporter
