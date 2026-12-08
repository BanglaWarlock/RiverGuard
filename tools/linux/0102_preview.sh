#!/usr/bin/env bash
# RiverGuard - generate (if needed) and open scenario_preview.html.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"
HTML_FILE="$CORE_DIR/data/scenario_preview.html"

if [[ ! -f "$HTML_FILE" ]]; then
    echo "[preview] scenario_preview.html not found - generating first..."
    mkdir -p "$CORE_DIR/data"
    docker build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[preview] ERROR: Build failed."; exit 1; }
    docker run --rm -v "$CORE_DIR/data:/app/data" riverguard-tools preview >/dev/null || { echo "[preview] ERROR: Preview generation failed."; exit 1; }
fi

echo "[preview] $HTML_FILE"
if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$HTML_FILE" >/dev/null 2>&1 &
fi
