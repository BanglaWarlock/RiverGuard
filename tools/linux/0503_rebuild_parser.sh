#!/usr/bin/env bash
# RiverGuard - rebuild the parser container from the latest local code.
# Only the parser is touched: MongoDB, Redis and the MQTT broker keep running.
# The image is built FIRST; if the build fails the running parser is left alone.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/../.." || exit 1

echo "[parser] building the new image (the running parser is not touched yet)..."
if ! docker compose build parser; then
    echo
    echo "[parser] BUILD FAILED - see the error above. The running parser was NOT touched."
    exit 1
fi

# A container started by the standalone 0500_run script has the same name; clear it so compose can take over.
docker rm -f riverguard-parser >/dev/null 2>&1 || true

if ! docker compose up -d --no-deps parser; then
    echo "[parser] could not start - see above."
    exit 1
fi
echo "[parser] rebuilt and running on the latest code. Logs: ./0501_logs_parser.sh"
