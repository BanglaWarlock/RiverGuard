#!/usr/bin/env bash
# RiverGuard - daily reporter container standalone (compose is the normal mode).
# It runs all the time and emails one report per day. Already running? Stop it first with ./0702_stop_reporter.sh.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REP_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/reporter"

docker network create riverguard-docker-network >/dev/null 2>&1 || true

if ! docker ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[reporter] riverguard-mongo is not running - start it first."
    exit 1
fi

if docker ps --filter "name=^riverguard-reporter$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-reporter"; then
    echo "[reporter] riverguard-reporter is already running. Stop it first with ./0702_stop_reporter.sh."
    exit 1
fi

docker build -t riverguard-reporter "$REP_DIR" || { echo "[reporter] build failed."; exit 1; }
docker rm -f riverguard-reporter >/dev/null 2>&1 || true

mkdir -p "$REP_DIR/state"
docker run -d --name riverguard-reporter --restart unless-stopped --network riverguard-docker-network \
    --label com.docker.compose.project=riverguard \
    --label com.docker.compose.service=reporter \
    --env-file "$REP_DIR/.env.docker" \
    -e DB_URI=mongodb://riverguard-mongo:27017 \
    -e STATE_DIR=/app/state \
    -v "$REP_DIR/state:/app/state" \
    riverguard-reporter || { echo "[reporter] run failed."; exit 1; }

echo "[reporter] running. Logs: ./0701_logs_reporter.sh   Send now: ./0703_reporter_send_now.sh"
