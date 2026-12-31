#!/usr/bin/env bash
# RiverGuard - stream live parser container logs.
if ! docker ps -a --filter "name=^riverguard-parser$" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    echo "[parser-logs] riverguard-parser container not found."
    exit 1
fi
echo "[parser-logs] Streaming live logs (Ctrl+C to exit)..."
docker logs -f --tail 100 riverguard-parser
