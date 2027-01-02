#!/usr/bin/env bash
# RiverGuard - stop the compose stack and clean up standalone containers/network.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

cd "$REPO_ROOT"

$DOCKER compose down --remove-orphans

$DOCKER rm -f \
    riverguard-api \
    riverguard-parser \
    riverguard-redis \
    riverguard-reporter \
    riverguard-eclipse \
    riverguard-mongo >/dev/null 2>&1 || true

$DOCKER network rm riverguard-docker-network >/dev/null 2>&1 || true
