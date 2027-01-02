#!/usr/bin/env bash
# RiverGuard - offline map: show which extra detailed places are switched on (the world to zoom 5 and Kuching to
# zoom 15 are always there).
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$DIR/_map_run.sh" list
RC=$?
echo "[map] Your list of places (open it in any editor, change the first number, save): $(cd "$DIR/../core" && pwd)/data/map_areas.txt"
exit $RC
