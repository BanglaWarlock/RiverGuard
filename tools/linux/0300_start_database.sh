#!/usr/bin/env bash
# RiverGuard - start MongoDB (official image, pinned).
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MONGO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/mongo"

$DOCKER network create riverguard-docker-network >/dev/null 2>&1 || true

if ! $DOCKER start riverguard-mongo >/dev/null 2>&1; then
    echo "[mongo] Creating the container..."
    $DOCKER run -d --name riverguard-mongo --restart unless-stopped \
        --network riverguard-docker-network \
        --label com.docker.compose.project=riverguard \
        --label com.docker.compose.service=mongo \
        -p 127.0.0.1:27017:27017 \
        -v "$MONGO_DIR/data:/data/db" \
        mongo:7.0 || { echo "[mongo] failed to create."; exit 1; }
fi

for i in $(seq 1 10); do
    if $DOCKER exec riverguard-mongo mongosh --quiet --eval "db.adminCommand('ping').ok" >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

echo "[mongo] running. mongodb://localhost:27017 (host) / mongodb://riverguard-mongo:27017 (network)"
echo "[mongo] browse the data: ./0302_explore_database.sh"

if $DOCKER ps -a --filter "name=^riverguard-parser$" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    echo "[mongo] Restarting riverguard-parser..."
    $DOCKER restart riverguard-parser >/dev/null
fi
