#!/usr/bin/env bash
# RiverGuard - stop the redis container. Data is kept; start it again with ./0400_start_redis.sh.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps --filter "name=^riverguard-redis$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-redis"; then
    echo "[redis] riverguard-redis is not running - nothing to stop."
    exit 0
fi
if ! $DOCKER stop riverguard-redis >/dev/null; then
    echo "[redis] failed to stop riverguard-redis - see the error above."
    exit 1
fi
echo "[redis] stopped. Live updates pause (the API keeps running and resumes when Redis is back)."
