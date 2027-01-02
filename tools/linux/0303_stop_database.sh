#!/usr/bin/env bash
# RiverGuard - stop the mongo container. Data is kept; start it again with ./0300_start_database.sh.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[mongo] riverguard-mongo is not running - nothing to stop."
    exit 0
fi
if ! $DOCKER stop riverguard-mongo >/dev/null; then
    echo "[mongo] failed to stop riverguard-mongo - see the error above."
    exit 1
fi
echo "[mongo] stopped. Parser and API cannot store or read data until it is started again."
