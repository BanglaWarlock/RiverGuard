#!/usr/bin/env bash
# RiverGuard - stop the mongo container. Data is kept; start it again with ./0300_start_database.sh.
if ! docker ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[mongo] riverguard-mongo is not running - nothing to stop."
    exit 0
fi
if ! docker stop riverguard-mongo >/dev/null; then
    echo "[mongo] failed to stop riverguard-mongo - see the error above."
    exit 1
fi
echo "[mongo] stopped. Parser and API cannot store or read data until it is started again."
