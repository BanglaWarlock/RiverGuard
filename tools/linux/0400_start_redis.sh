#!/usr/bin/env bash
# RiverGuard - start the Redis server (Docker container), standalone.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

$DOCKER network create riverguard-docker-network >/dev/null 2>&1 || true

if ! $DOCKER start riverguard-redis >/dev/null 2>&1; then
    echo "[redis] Creating the container..."
    $DOCKER run -d --name riverguard-redis --restart unless-stopped \
        --network riverguard-docker-network \
        --label com.docker.compose.project=riverguard \
        --label com.docker.compose.service=redis \
        -p 127.0.0.1:6379:6379 \
        redis:alpine || { echo "[redis] failed to create."; exit 1; }
fi

echo "[redis] running. localhost:6379 (host) / riverguard-redis:6379 (network)"
