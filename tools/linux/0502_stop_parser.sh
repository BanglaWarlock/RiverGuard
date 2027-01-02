#!/usr/bin/env bash
# RiverGuard - stop the parser container. Data is kept; start it again with ./0500_run_parser.sh.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps --filter "name=^riverguard-parser$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    echo "[parser] riverguard-parser is not running - nothing to stop."
    exit 0
fi
if ! $DOCKER stop riverguard-parser >/dev/null; then
    echo "[parser] failed to stop riverguard-parser - see the error above."
    exit 1
fi
echo "[parser] stopped. Incoming MQTT messages are not stored until it is started again."
