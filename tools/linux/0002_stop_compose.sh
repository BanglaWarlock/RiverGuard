#!/usr/bin/env bash
# RiverGuard - stop the compose stack and clean up standalone containers/network.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

cd "$REPO_ROOT"

docker compose down --remove-orphans

docker rm -f \
    riverguard-api \
    riverguard-parser \
    riverguard-redis \
    riverguard-reporter \
    riverguard-eclipse \
    riverguard-mongo >/dev/null 2>&1 || true

docker network rm riverguard-docker-network >/dev/null 2>&1 || true
