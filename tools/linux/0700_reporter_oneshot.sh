#!/usr/bin/env bash
# RiverGuard - daily report task, run by cron / systemd timer (headless).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REP_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/reporter"
LOG="$REP_DIR/reporter_task.log"

echo "===== $(date -Iseconds) =====" >> "$LOG"

if ! docker ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[reporter] riverguard-mongo is not running - compose stack down?" >> "$LOG"
    exit 1
fi

if ! docker build -t riverguard-reporter "$REP_DIR" >> "$LOG" 2>&1; then
    echo "[reporter] image build FAILED - stale image not run, nothing sent." >> "$LOG"
    exit 1
fi

mkdir -p "$REP_DIR/state"
docker run --rm \
    --network riverguard-docker-network \
    -e DB_URI=mongodb://riverguard-mongo:27017 \
    --env-file "$REP_DIR/.env.docker" \
    -v "$REP_DIR/state:/app/state" \
    riverguard-reporter >> "$LOG" 2>&1
