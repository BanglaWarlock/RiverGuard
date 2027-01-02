#!/usr/bin/env bash
# RiverGuard - stream live parser container logs.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps -a --filter "name=^riverguard-parser$" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    echo "[parser-logs] riverguard-parser container not found."
    exit 1
fi
echo "[parser-logs] Streaming live logs (Ctrl+C to exit)..."
$DOCKER logs -f --tail 100 riverguard-parser
