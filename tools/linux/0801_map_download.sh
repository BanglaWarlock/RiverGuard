#!/usr/bin/env bash
# RiverGuard - offline map: download / update the map. Shows the plan and sizes first and asks "Download now? [y/N]".
# The files go straight into api/web/maps; the website picks them up within a minute (no restart needed).
exec "$(dirname "${BASH_SOURCE[0]}")/_map_run.sh"
