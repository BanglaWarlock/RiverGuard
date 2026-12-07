#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f "$(pwd)/data/scenario_preview.html" ]; then
    echo "[preview] scenario_preview.html not found - generating first..."
    mkdir -p "$(pwd)/data"
    docker build -q -t riverguard-tools . >/dev/null
    docker run --rm -v "$(pwd)/data:/app/data" riverguard-tools matrix >/dev/null
fi

xdg-open "$(pwd)/data/scenario_preview.html" >/dev/null 2>&1 || echo "Open $(pwd)/data/scenario_preview.html in your browser."