#!/usr/bin/env bash
# RiverGuard - stream live API container logs.
if ! docker ps -a --filter "name=^riverguard-api$" --format "{{.Names}}" | grep -qx "riverguard-api"; then
    echo "[api-logs] riverguard-api container not found."
    exit 1
fi
echo "[api-logs] Streaming live logs (Ctrl+C to exit)..."
docker logs -f --tail 100 riverguard-api
