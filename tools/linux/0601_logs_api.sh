#!/usr/bin/env bash
# RiverGuard - stream live API container logs.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps -a --filter "name=^riverguard-api$" --format "{{.Names}}" | grep -qx "riverguard-api"; then
    echo "[api-logs] riverguard-api container not found."
    exit 1
fi
echo "[api-logs] Streaming live logs (Ctrl+C to exit)..."
$DOCKER logs -f --tail 100 riverguard-api
