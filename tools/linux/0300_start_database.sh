#!/usr/bin/env bash
# RiverGuard - start MongoDB (official image, pinned).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MONGO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/mongo"

docker network create riverguard-docker-network >/dev/null 2>&1 || true

if ! docker start riverguard-mongo >/dev/null 2>&1; then
    echo "[mongo] Creating the container..."
    docker run -d --name riverguard-mongo --restart unless-stopped \
        --network riverguard-docker-network \
        --label com.docker.compose.project=riverguard \
        --label com.docker.compose.service=mongo \
        -p 27017:27017 \
        -v "$MONGO_DIR/data:/data/db" \
        mongo:7.0 || { echo "[mongo] failed to create."; exit 1; }
fi

for i in $(seq 1 10); do
    if docker exec riverguard-mongo mongosh --quiet --eval "db.adminCommand('ping').ok" >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

echo "[mongo] running. mongodb://localhost:27017 (host) / mongodb://riverguard-mongo:27017 (network)"
echo "[mongo] browse the data: ./0302_explore_database.sh"

if docker ps -a --filter "name=^riverguard-parser$" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    echo "[mongo] Restarting riverguard-parser..."
    docker restart riverguard-parser >/dev/null
fi
