#!/usr/bin/env bash
# RiverGuard - stop the parser container. Data is kept; start it again with ./0500_run_parser.sh.
if ! docker ps --filter "name=^riverguard-parser$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-parser"; then
    echo "[parser] riverguard-parser is not running - nothing to stop."
    exit 0
fi
if ! docker stop riverguard-parser >/dev/null; then
    echo "[parser] failed to stop riverguard-parser - see the error above."
    exit 1
fi
echo "[parser] stopped. Incoming MQTT messages are not stored until it is started again."
