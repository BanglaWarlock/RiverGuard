# RiverGuard tools (core)

One image, one entry point (`cli.py`). Defaults come from the environment (`DB_URI`, `DB_NAME`, `MQTT_BROKER`,
`MQTT_PORT`, `SEED_NETWORK`, `SEED_CENTER_LAT`, `SEED_CENTER_LNG`); a blank value counts as unset.
Keep `./data` mounted so `scenario.json` (the seed result: gateway, links, what was seeded) survives between runs.

| command | what it does |
|---|---|
| `generate [--seed N]` | new random scenario: 12 nodes NODE-01..12 around the centre, NODE-06 in the middle |
| `seed-db [--days 7] [--speed 2] [--regenerate]` | a week of history written like the parser writes it (first runs the seeded-data clear, so you always start clean; `--no-clear` refuses instead) |
| `preview` | self-contained HTML (no database, no internet) of exactly what `seed-db` writes |
| `simulate [--rate 10] [--round 3] [--legacy-topic] [--no-faults] [--skip .04] [--stale .06] [--reboots .0008] [--duration S]` | cold-starts every node and publishes live MQTT |
| `clear-db --mode seeded` | deletes seeded nodes' history, route_changes, the seed network's blacklists, then the node docs; clears the retained blacklist topic |
| `clear-db --mode all [--keep-collections]` | drops every collection (parser or seeder re-create the time-series ones); `--keep-collections` only empties them |
| `update-map [--estimate] [--yes] [list [text]]` | offline map: world to zoom 5 + Kuching to zoom 15 + the places you switch on in `data/map_areas.txt`; shows exact sizes and asks first (see `docs/OFFLINE_MAP_UPDATER.md`; run it with the `0800`-`0803` map scripts) |


Layout: `engine/` (radio model, scenario, mesh routing, sensors) is shared by `db_seeder/` and `simulator/`.
`db_clearer/` has both clearers. Tests: `python -m pytest tests -q` from this folder. `map_updater/` is the offline map updater (`places.json` is the built-in country/city list, `build_places.py` regenerates it from Natural Earth). Seeded data is marked only by `is_seeded: true` on `nodes` documents.
