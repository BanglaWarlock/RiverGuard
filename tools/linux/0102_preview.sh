#!/usr/bin/env bash
# RiverGuard - rebuild the preview of the seeded week and open it in the browser.
# It is regenerated every time, so it always matches the current scenario.json.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "$SCRIPT_DIR/../core" && pwd)"
HTML_FILE="$CORE_DIR/data/scenario_preview.html"

mkdir -p "$CORE_DIR/data"
docker build -q -t riverguard-tools "$CORE_DIR" >/dev/null || { echo "[preview] ERROR: Build failed."; exit 1; }
echo "[preview] Generating (about 15 seconds)..."
docker run --rm -v "$CORE_DIR/data:/app/data" riverguard-tools preview "$@" || { echo "[preview] ERROR: Preview generation failed."; exit 1; }

echo "[preview] $HTML_FILE"
if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$HTML_FILE" >/dev/null 2>&1 &
fi
exit 0
