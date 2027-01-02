#!/usr/bin/env bash
# RiverGuard - API container standalone (debugging; compose is the normal mode).
# Already running? Stop it first with ./0602_stop_api.sh.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
API_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/api"

$DOCKER network create riverguard-docker-network >/dev/null 2>&1 || true

if ! $DOCKER ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[api] riverguard-mongo is not running - start it first."
    exit 1
fi

if $DOCKER ps --filter "name=^riverguard-api$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-api"; then
    echo "[api] riverguard-api is already running. Stop it first with ./0602_stop_api.sh."
    exit 1
fi

$DOCKER build -t riverguard-api "$API_DIR" || { echo "[api] build failed."; exit 1; }
$DOCKER rm -f riverguard-api >/dev/null 2>&1 || true

mkdir -p "$API_DIR/logs" "$API_DIR/web/maps"
$DOCKER run -d --name riverguard-api --restart unless-stopped --network riverguard-docker-network \
    --label com.docker.compose.project=riverguard \
    --label com.docker.compose.service=api \
    --env-file "$API_DIR/.env.docker" \
    -p 8000:8000 \
    -v "$API_DIR/logs:/app/logs" \
    -v "$API_DIR/web/maps:/app/web/maps:ro" \
    riverguard-api || { echo "[api] run failed."; exit 1; }

echo "[api] running. http://localhost:8000 (Logs: ./0601_logs_api.sh)"
