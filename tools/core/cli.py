"""
RiverGuard tools.

  generate               new random scenario (12 nodes around the demo centre) -> data/scenario.json
  seed-db                write a week of seeded history into MongoDB
  preview                self-contained HTML report of the seeded week (no database needed)
  simulate               cold-start every node and publish live MQTT messages
  clear-db --mode seeded | all
  update-map             download / refresh the offline map (needs internet; asks before downloading; --help)
"""
import argparse
import datetime
import sys

import settings


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "update-map":      # needs no database, so it is handled before the other commands
        import map_updater
        return map_updater.main(argv[1:])
    ap = argparse.ArgumentParser(prog="riverguard-tools", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="create a new scenario")
    g.add_argument("--seed", type=int, help="fixed seed for a repeatable scenario")

    s = sub.add_parser("seed-db", help="seed MongoDB")
    s.add_argument("--days", type=float, default=7)
    s.add_argument("--speed", type=float, default=2.0, help="report rate relative to real (default 2 = every 2.5 min)")
    s.add_argument("--regenerate", action="store_true", help="make a new scenario first")
    s.add_argument("--no-clear", action="store_true", help="do not clear previous seeded data first; refuse if it exists")
    s.add_argument("--seed", type=int)

    p = sub.add_parser("preview", help="write the HTML preview")
    p.add_argument("--days", type=float, default=7)
    p.add_argument("--speed", type=float, default=2.0)
    p.add_argument("--regenerate", action="store_true")
    p.add_argument("--out", default=settings.PREVIEW_FILE)

    m = sub.add_parser("simulate", help="live MQTT simulator")
    m.add_argument("--rate", type=float, default=10.0, help="reports per node relative to real (default 10 = every 30 s)")
    m.add_argument("--round", type=float, default=3.0, help="seconds between mesh rounds (default 3)")
    m.add_argument("--network", default=settings.SEED_NETWORK)
    m.add_argument("--legacy-topic", action="store_true", help="also publish blacklists on mesh/control/blacklist")
    m.add_argument("--no-link-events", dest="link_events", action="store_false", help="no cuts / fades / improvements of radio links")
    m.add_argument("--no-faults", action="store_true", help="never publish blacklist changes")
    m.add_argument("--skip", type=float, default=0.04, help="chance a node does nothing at a scheduled report")
    m.add_argument("--stale", type=float, default=0.06, help="chance a message is held back and sent after the next one")
    m.add_argument("--reboots", type=float, default=0.0008, help="chance per node per round of a power cycle")
    m.add_argument("--duration", type=float, help="stop after N seconds")
    m.add_argument("--seed", type=int)

    c = sub.add_parser("clear-db", help="remove data")
    c.add_argument("--mode", choices=["seeded", "all"], required=True)
    c.add_argument("--flagged-only", action="store_true", help="seeded mode: only nodes with is_seeded (ignore scenario.json ids)")
    c.add_argument("--keep-collections", action="store_true", help="all mode: only empty the RiverGuard collections instead of dropping everything")
    c.add_argument("--no-mqtt", action="store_true", help="do not touch retained broker topics")

    a = ap.parse_args(argv)
    if a.cmd == "generate":
        from engine.scenario import generate_scenario
        from db_seeder.seed_db import save_scenario
        sc = generate_scenario(seed=a.seed)
        save_scenario(sc)
        print(f"[generate] {len(sc['nodes'])} nodes, {len(sc['links'])} links, gateway {sc['gateway']}, seed {sc['seed']}")
    elif a.cmd == "seed-db":
        from db_seeder.seed_db import seed_database
        ds = seed_database(days=a.days, speed=a.speed, regenerate=a.regenerate, seed=a.seed, clear_first=not a.no_clear)
        try:                                    # the preview of exactly this seed, ready in data/
            from db_seeder.preview import write_preview
            write_preview(ds, settings.PREVIEW_FILE)
        except Exception as e:                  # never fail a finished seed over the HTML
            print(f"[seed-db] preview not written ({e})")
    elif a.cmd == "preview":
        from db_seeder.seed_db import load_or_create_scenario
        from db_seeder.dataset import build_dataset
        from db_seeder.preview import write_preview
        sc = load_or_create_scenario(regenerate=a.regenerate)
        ls = sc.get("last_seed")
        end = datetime.datetime.fromisoformat(ls["end"]) if ls and not a.regenerate else \
            datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
        days = ls["days"] if ls and not a.regenerate else a.days
        speed = ls["speed"] if ls and not a.regenerate else a.speed
        ds = build_dataset(sc, end - datetime.timedelta(days=days), days=days, speed=speed)
        write_preview(ds, a.out)
    elif a.cmd == "simulate":
        from simulator.simulator import run_simulator
        run_simulator(a)
    elif a.cmd == "clear-db":
        from db_clearer.db_clear import clear_seeded, clear_all
        if a.mode == "seeded":
            clear_seeded(flagged_only=a.flagged_only, mqtt_clear=not a.no_mqtt)
        else:
            clear_all(mqtt_clear=not a.no_mqtt, keep_collections=a.keep_collections)


if __name__ == "__main__":
    sys.exit(main())
