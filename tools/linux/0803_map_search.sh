#!/usr/bin/env bash
# RiverGuard - offline map: find a country or city in the list (shows its current number).
# It first prints every country you can type, then asks for a word.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$DIR/_map_run.sh" names
echo
read -r -p "Part of a country or city name (for example thai), Enter to cancel: " WORD
[ -z "$WORD" ] && { echo "Nothing typed."; exit 0; }
exec "$DIR/_map_run.sh" list "$WORD"
