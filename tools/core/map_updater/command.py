"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

RiverGuard offline map updater: the command (`cli.py update-map`, or the 0800_update_map scripts).
Runs on any computer WITH internet; the server itself never needs it.

What a run does
  1. Reads data/map_areas.txt (your choice of detailed places; new places are added with 0, see places.py).
  2. Asks Protomaps for the newest daily build, works out the files needed and asks the pmtiles tool for the EXACT
     size of each one (a few seconds, nothing is downloaded yet).
  3. Prints the table and asks "continue?". Nothing is downloaded before you say yes.
  4. Downloads every file that is new or out of date. Files that are already current are kept as they are.
  5. Swaps the new files in, removes files of places you switched off, writes maps/meta.json (the website watches
     it and picks up a new map by itself). A failed or interrupted run never touches the map in use.

Exit codes: 0 updated / up to date / you said no, 1 failed, 2 no internet (nothing changed).

Examples
  update-map                  show the plan and sizes, ask, then download
  update-map --estimate       show the plan and sizes only
  update-map --yes            no question (for a script)
  update-map --check          only say whether a newer basemap build exists
  update-map --small          just Kuching, one 6 MB file (quick test)
  update-map list             the places that are switched on;  list thai  searches the whole list
  update-map names            every country name you can search for
"""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone

from . import places, plan, pmtiles_tool as pt
from .pmtiles_tool import Offline, log

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.dirname(HERE)
BIN_DIR = os.environ.get("MAP_BIN_DIR") or os.path.join(CORE, "data", "bin")
DEFAULT_OUT = os.environ.get("MAP_OUT") or os.path.join(CORE, "..", "..", "api", "web", "maps")
DEFAULT_AREAS = os.environ.get("MAP_AREAS") or os.path.join(CORE, "data", "map_areas.txt")        # per computer, not in git


def human(n):
    for unit, size in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= size:
            return f"{n / size:.1f} {unit}" if size > 1e6 else f"{n / size:.0f} {unit}"
    return f"{n} B"


def read_meta(out_dir):
    try:
        with open(os.path.join(out_dir, "meta.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def current_files(meta, build_key, out_dir):
    """{file: size} for files in meta that were built from this exact build and still exist."""
    if meta.get("build") != build_key:
        return {}
    have = {}
    for item in meta.get("files", []):
        path = os.path.join(out_dir, item["file"])
        if os.path.isfile(path) and os.path.getsize(path) == item["size_bytes"]:
            have[item["file"]] = item
    return have


def same_spec(item, job):
    return item and item["box"] == job["box"] and item["minzoom"] == job["minzoom"] and item["maxzoom"] == job["maxzoom"]


def job_spec(j):
    return {"box": [float(v) for v in j.box], "minzoom": j.minzoom, "maxzoom": j.maxzoom}


def print_plan(jobs, sizes, reuse, skipped, build, out_dir):
    log(f"basemap build {build['key'].split('.')[0]} (OpenStreetMap data, Protomaps version {build.get('version')})")
    labels = {j.file: j.name + (" (default)" if j.default else "") for j in jobs}
    width = max(len(v) for v in labels.values()) + 2
    print(f"\n  {'area':<{width}}{'zoom':<8}{'download':>10}")
    total = 0
    for j in jobs:
        have = j.file in reuse
        shown = 0 if have else sizes[j.file]
        total += shown
        print(f"  {labels[j.file]:<{width}}{f'{j.minzoom}-{j.maxzoom}':<8}{human(shown):>10}" + ("  already have" if have else ""))
    print(f"  {'-' * (width + 18)}\n  {'to download now':<{width + 8}}{human(total):>10}")
    for name, why in skipped:
        print(f"  (not needed: {name}, {why})")
    try:
        free = shutil.disk_usage(out_dir).free
        print(f"  free space here: {human(free)}")
    except OSError:
        free = None
    print()
    return total, free


def log_first_run():
    log("Your list of places was just created: tools/core/data/map_areas.txt (every place is 0 = off).")
    log("Open it in any editor, change the first number of the places you want detailed, save, then run the plan again.")


def _size_key(j):
    return "{}|{}|{}".format(",".join(str(v) for v in j.box), j.minzoom, j.maxzoom)


def estimate_sizes(cli, build_key, jobs, areas_file):
    """Exact sizes from the map server, remembered next to the choice file (map_estimates.json).

    A size only depends on the build and the rectangle and zoom range, so the plan script and the download script
    share it. Sizes are only ever ADDED: a rectangle already known is not asked again, a new or changed one is asked and
    saved, and nothing is removed when the list shrinks (switching an area back on is then instant). A newer build
    throws the whole memory away, because sizes change with every build."""
    path = os.path.join(os.path.dirname(areas_file), "map_estimates.json")
    saved = {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("build") == build_key:
            saved = {k: int(v) for k, v in data.get("sizes", {}).items()}
    except (OSError, ValueError, AttributeError):
        pass
    asked = 0
    sizes = {}
    for j in jobs:
        key = _size_key(j)
        if key not in saved:
            if not asked:
                log("asking the map server for exact sizes ...")
            saved[key] = pt.estimate(cli, build_key, j.box, j.minzoom, j.maxzoom)
            asked += 1
            _save_estimates(path, build_key, saved)        # saved one by one: a Ctrl+C loses nothing
        sizes[j.file] = saved[key]
    if jobs and not asked:
        log("sizes taken from the last plan (same build, same areas) - nothing to ask the server.")
    return sizes


def _save_estimates(path, build_key, sizes):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"build": build_key, "sizes": sizes}, fh, indent=1)
        os.replace(tmp, path)
    except OSError:
        pass                                               # only a speed-up; never fail because of it


def update(args):
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    areas_file = os.path.abspath(args.areas)

    if args.small:
        jobs, skipped = plan.small_plan()
    else:
        entries, problems, added = places.sync(areas_file)
        if added and added == len(entries):
            log_first_run()
        for p in problems:
            log(f"map_areas.txt {p}")
        if problems:
            raise ValueError("fix the lines above in " + areas_file + " and run again")
        if added:
            log(f"{added} new place(s) added to {os.path.basename(areas_file)} (value 0)")
        jobs, skipped = plan.build_plan(entries)

    build = pt.latest_build(args.build)
    meta = read_meta(out_dir)
    have = current_files(meta, build["key"], out_dir)
    old_by_file = {i["file"]: i for i in meta.get("files", [])}
    reuse = {j.file for j in jobs if j.file in have and same_spec(old_by_file.get(j.file), job_spec(j)) and not args.force}
    wanted_files = {j.file for j in jobs}
    stale = [f for f in old_by_file if f not in wanted_files]

    if meta.get("build") == build["key"] and reuse == wanted_files and not stale and not args.force:
        log(f"up to date (build {build['key'].split('.')[0]}) - nothing to do.")
        return 0
    if args.check:
        log(f"a newer build, or a different choice of areas, is waiting (yours: {meta.get('build', 'none')}). "
            "Run without --check to see the plan.")
        return 0

    cli = pt.find_cli(BIN_DIR)
    sizes = estimate_sizes(cli, build["key"], [j for j in jobs if j.file not in reuse], areas_file)
    total, free = print_plan(jobs, sizes, reuse, skipped, build, out_dir)
    if stale:
        log("removed at the end: " + ", ".join(stale))
    if args.estimate:
        return 0
    if free is not None and total * 1.05 > free:
        raise RuntimeError(f"not enough free space ({human(free)}) for {human(total)}")
    if not args.yes:
        if not sys.stdin.isatty():
            log("no terminal to ask on: run again with --yes to download, or --estimate to only see the plan.")
            return 1
        if input("Download now? [y/N] ").strip().lower() not in ("y", "yes"):
            log("stopped, nothing changed.")
            return 0

    staged, tile_meta = [], {}
    try:
        for n, j in enumerate((j for j in jobs if j.file not in reuse), 1):
            dest = os.path.join(out_dir, j.file + ".new")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.exists(dest):
                os.remove(dest)
            staged.append(dest)
            log(f"[{n}/{len(sizes)}] {j.name}, zoom {j.minzoom}-{j.maxzoom} ({human(sizes[j.file])}) ...")
            began = time.time()
            pt.extract(cli, build["key"], j.box, j.minzoom, j.maxzoom, dest)
            tile_meta = pt.verify(cli, dest) or tile_meta
            log(f"      done in {time.time() - began:.0f} s")
        for dest in staged:                                   # everything downloaded and checked: swap in
            os.replace(dest, dest[:-4])
        staged = []
        for f in stale:
            path = os.path.join(out_dir, f)
            if os.path.isfile(path):
                os.remove(path)
        for sub in {os.path.dirname(os.path.join(out_dir, f)) for f in stale}:
            if sub != out_dir and os.path.isdir(sub) and not os.listdir(sub):
                os.rmdir(sub)
    finally:
        for leftover in staged:
            if os.path.exists(leftover):
                os.remove(leftover)

    files = [{"name": j.name, "file": j.file, **job_spec(j), "size_bytes": os.path.getsize(os.path.join(out_dir, j.file))} for j in jobs]
    old_osm = meta.get("osm_data_time") if reuse else None
    info = {
        "build": build["key"],
        "build_date": build["key"].split(".")[0],
        "basemap_version": build.get("version"),
        "osm_data_time": tile_meta.get("planetiler:osm:osmosisreplicationtime") or old_osm,
        "base_maxzoom": jobs[0].maxzoom,
        "maxzoom": max(j.maxzoom for j in jobs),
        "files": files,
        "size_bytes": sum(f["size_bytes"] for f in files),
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Protomaps basemap, OpenStreetMap data (ODbL)",
    }
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    log(f"done: {len(files)} file(s), {human(info['size_bytes'])} in {out_dir}")
    log("The API container must see this folder (volume api/web/maps -> /app/web/maps); see docs/OFFLINE_MAP.md.")
    return 0


def list_places(areas_file, search):
    entries, problems, added = places.sync(os.path.abspath(areas_file))
    if added and added == len(entries):
        log_first_run()
    for p in problems:
        log(f"map_areas.txt {p}")
    shown = [e for e in entries if (search.lower() in e.name.lower() or search.lower() in e.region.lower())] if search else \
            [e for e in entries if e.value or e.is_default]
    if not shown:
        log("nothing matches." if search else "no extra places switched on (only the defaults: world to zoom 5, Kuching to zoom 15).")
        return 0
    for e in shown:
        print(e.line())
    log(f"{len(shown)} line(s). Change the first number in {areas_file}, then run update-map.")
    return 0


def print_names():
    """Every country the user can type, grouped by region, wrapped to fit a terminal."""
    import textwrap
    countries = [pl for pl in places.load_places() if pl["kind"] == "country"]
    for region in sorted({c["region"] for c in countries}):
        names = sorted(c["name"] for c in countries if c["region"] == region)
        print(f"\n{region.upper()} ({len(names)})")
        print(textwrap.fill(", ".join(names), width=96, initial_indent="  ", subsequent_indent="  "))
    print("\nCities are written 'City, Country' (for example 'Bangkok, Thailand'): about a thousand of the biggest cities "
          "and every capital.\nSearching a country name also finds its cities.\n")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="update-map", description="Update the RiverGuard offline map.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("action", nargs="?", choices=["list", "names"],
                   help="'list' shows the switched-on places (add a word to search all places); 'names' prints every country")
    p.add_argument("search", nargs="?", default="", help="with 'list': text to search for")
    p.add_argument("--areas", default=DEFAULT_AREAS, help="choice file (default data/map_areas.txt)")
    p.add_argument("--out", default=DEFAULT_OUT, help="folder for the map (default api/web/maps)")
    p.add_argument("--small", action="store_true", help="just Kuching, one 6 MB file")
    p.add_argument("--estimate", action="store_true", help="show the plan and sizes, download nothing")
    p.add_argument("--yes", "-y", action="store_true", help="do not ask before downloading")
    p.add_argument("--check", action="store_true", help="only report whether a newer build or a change of choice is waiting")
    p.add_argument("--force", action="store_true", help="download everything again, even if current")
    p.add_argument("--build", help="use this build (e.g. 20261231) instead of the newest")
    p.add_argument("--loop", action="store_true", help="when offline, retry until it works (needs --yes)")
    p.add_argument("--retry-minutes", type=int, default=60)
    args = p.parse_args(argv)
    if args.action == "names":
        return print_names()
    if args.action == "list":
        return list_places(args.areas, args.search)
    while True:
        try:
            return update(args)
        except Offline as e:
            log(f"no internet - nothing changed ({e}).")
            if not args.loop:
                return 2
            log(f"trying again in {args.retry_minutes} minutes (Ctrl+C to stop).")
            time.sleep(args.retry_minutes * 60)
        except (RuntimeError, ValueError, OSError) as e:
            log(f"failed: {e}")
            return 1
        except KeyboardInterrupt:
            log("stopped, the map in use was not changed.")
            return 1


if __name__ == "__main__":
    sys.exit(main())
