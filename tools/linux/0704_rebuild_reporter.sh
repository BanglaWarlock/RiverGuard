#!/usr/bin/env bash
# RiverGuard - rebuild the reporter container from the latest local code.
# Only the reporter is touched: everything else keeps running.
# The image is built FIRST; if the build fails the running reporter is left alone.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/../.." || exit 1

echo "[reporter] building the new image (the running reporter is not touched yet)..."
if ! docker compose build reporter; then
    echo
    echo "[reporter] BUILD FAILED - see the error above. The running reporter was NOT touched."
    exit 1
fi

# A container started by the standalone 0700_run script has the same name; clear it so compose can take over.
docker rm -f riverguard-reporter >/dev/null 2>&1 || true

if ! docker compose up -d --no-deps reporter; then
    echo "[reporter] could not start - see above."
    exit 1
fi
echo "[reporter] rebuilt and running on the latest code. Logs: ./0701_logs_reporter.sh"
