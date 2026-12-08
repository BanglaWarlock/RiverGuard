#!/usr/bin/env bash
# RiverGuard - print the 11-node link matrix to the terminal.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"

mkdir -p "$CORE_DIR/data"
docker build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[matrix] ERROR: Build failed."; exit 1; }

docker run --rm \
    -v "$CORE_DIR/data:/app/data" \
    riverguard-tools matrix
