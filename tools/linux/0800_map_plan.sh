#!/usr/bin/env bash
# RiverGuard - offline map: show what WOULD be downloaded and how big it is. Downloads nothing, changes nothing.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$DIR/_map_run.sh" --estimate
RC=$?
echo "[map] Your list of places (open it in any editor, change the first number, save): $(cd "$DIR/../core" && pwd)/data/map_areas.txt"
exit $RC
