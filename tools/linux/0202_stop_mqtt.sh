#!/usr/bin/env bash
# RiverGuard - stop the mqtt container. Data is kept; start it again with ./0200_start_mqtt.sh.
if ! docker ps --filter "name=^riverguard-eclipse$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-eclipse"; then
    echo "[mqtt] riverguard-eclipse is not running - nothing to stop."
    exit 0
fi
if ! docker stop riverguard-eclipse >/dev/null; then
    echo "[mqtt] failed to stop riverguard-eclipse - see the error above."
    exit 1
fi
echo "[mqtt] stopped. Nodes cannot reach the system until it is started again."
