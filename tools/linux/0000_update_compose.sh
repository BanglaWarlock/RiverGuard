#!/usr/bin/env bash
# RiverGuard - update to the latest version and restart the stack.
set -e

UPDATE_URL="https://github.com/BanglaWarlock/RiverGuard/archive/refs/heads/main.zip"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

cd "$REPO_ROOT"

if ! curl -fsSL --max-time 10 -I "$UPDATE_URL" >/dev/null 2>&1; then
    echo "[update] no internet connection - stack left running, nothing changed."
    exit 1
fi

if ! curl -fsSL -o update.zip "$UPDATE_URL"; then
    echo "[update] download failed - stack left running, nothing changed."
    rm -f update.zip
    exit 1
fi

rm -rf RiverGuard-main
if command -v unzip >/dev/null 2>&1; then
    unzip -q -o update.zip || {
        echo "[update] extraction failed - download was corrupt or interrupted."
        rm -rf update.zip RiverGuard-main
        exit 1
    }
else
    python3 -m zipfile -e update.zip . || {
        echo "[update] extraction failed - download was corrupt or interrupted."
        rm -rf update.zip RiverGuard-main
        exit 1
    }
fi

cp -rf RiverGuard-main/. "$REPO_ROOT/"
rm -rf update.zip RiverGuard-main
chmod +x "$SCRIPT_DIR"/*.sh 2>/dev/null || true

"$SCRIPT_DIR/0001_start_compose.sh"
docker build -q -t riverguard-tools "$SCRIPT_DIR/../core" >/dev/null
docker build -q -t riverguard-reporter "$REPO_ROOT/reporter" >/dev/null

echo "[update] repository, compose stack, tools, and reporter updated."
