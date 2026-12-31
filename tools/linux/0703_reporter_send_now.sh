#!/usr/bin/env bash
# RiverGuard - send reports from the running reporter container, outside the daily schedule.
#   ./0703_reporter_send_now.sh                 send every day that is due now (normally nothing: the daily run did it)
#   ./0703_reporter_send_now.sh 2026-10-13      re-send ONE day (state is not changed; good for a lost email or a test)
#   ./0703_reporter_send_now.sh --check         check the settings and the database, send nothing
if ! docker ps --filter "name=^riverguard-reporter$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-reporter"; then
    echo "[reporter] riverguard-reporter is not running - start it first."
    exit 1
fi
case "$1" in
    "")        docker exec riverguard-reporter python reporter.py --once ;;
    --check)   docker exec riverguard-reporter python reporter.py --check ;;
    *)         docker exec riverguard-reporter python reporter.py --day "$1" ;;
esac
