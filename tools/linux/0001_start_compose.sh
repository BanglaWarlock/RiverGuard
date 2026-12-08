#!/usr/bin/env bash
# RiverGuard - start the compose stack (cleans up all containers first).
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

cd "$REPO_ROOT"

"$SCRIPT_DIR/0002_stop_compose.sh"

docker compose build parser api
docker compose up --build -d
