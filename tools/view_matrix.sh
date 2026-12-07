#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

mkdir -p "$(pwd)/data"
docker build -q -t riverguard-tools . >/dev/null

docker run --rm \
    -v "$(pwd)/data:/app/data" \
    riverguard-tools matrix