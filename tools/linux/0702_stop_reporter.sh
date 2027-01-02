#!/usr/bin/env bash
# RiverGuard - stop the reporter container. No reports are sent while it is stopped; when it starts again it
# sends the days it missed (up to 7). Start it with ./0700_run_reporter.sh (or compose).
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps --filter "name=^riverguard-reporter$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-reporter"; then
    echo "[reporter] riverguard-reporter is not running - nothing to stop."
    exit 0
fi
if ! $DOCKER stop riverguard-reporter >/dev/null; then
    echo "[reporter] failed to stop riverguard-reporter - see the error above."
    exit 1
fi
echo "[reporter] stopped."
