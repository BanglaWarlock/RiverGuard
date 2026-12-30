#!/usr/bin/env bash
# RiverGuard - stop the api container. Data is kept; start it again with ./0600_run_api.sh.
if ! docker ps --filter "name=^riverguard-api$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-api"; then
    echo "[api] riverguard-api is not running - nothing to stop."
    exit 0
fi
if ! docker stop riverguard-api >/dev/null; then
    echo "[api] failed to stop riverguard-api - see the error above."
    exit 1
fi
echo "[api] stopped. The website and REST API are down until it is started again."
