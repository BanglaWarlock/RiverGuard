#!/usr/bin/env bash
# RiverGuard - stream live reporter container logs.
if ! docker ps -a --filter "name=^riverguard-reporter$" --format "{{.Names}}" | grep -qx "riverguard-reporter"; then
    echo "[reporter-logs] riverguard-reporter container not found."
    exit 1
fi
echo "[reporter-logs] Streaming live logs (Ctrl+C to exit)..."
docker logs -f --tail 100 riverguard-reporter
