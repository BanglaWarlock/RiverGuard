#!/usr/bin/env bash
# RiverGuard - parser container standalone (debugging; compose is the normal mode).
# Already running? Stop it first with ./0502_stop_parser.sh.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARSER_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/parser"

docker network create riverguard-docker-network >/dev/null 2>&1 || true

if ! docker ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[parser] riverguard-mongo is not running - start it first."
    exit 1
fi

if ! docker ps --filter "name=^riverguard-eclipse$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-eclipse"; then
    echo "[parser] riverguard-eclipse is not running - start it first."
    exit 1
fi

if docker ps --filter "name=^riverguard-parser$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    echo "[parser] riverguard-parser is already running. Stop it first with ./0502_stop_parser.sh."
    exit 1
fi

docker build -t riverguard-parser "$PARSER_DIR" || { echo "[parser] build failed."; exit 1; }
docker rm -f riverguard-parser >/dev/null 2>&1 || true

mkdir -p "$PARSER_DIR/logs"
docker run -d --name riverguard-parser --restart unless-stopped --network riverguard-docker-network \
    --label com.docker.compose.project=riverguard \
    --label com.docker.compose.service=parser \
    --env-file "$PARSER_DIR/.env.docker" \
    -v "$PARSER_DIR/logs:/app/logs" \
    riverguard-parser || { echo "[parser] run failed."; exit 1; }

echo "[parser] running. Logs: ./0501_logs_parser.sh"
