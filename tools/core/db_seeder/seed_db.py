"""
Writes a seeded week into MongoDB, using the same schema the parser writes.
History goes into the time-series collections, live state into `nodes` (is_seeded: true),
the change log into `route_changes` and the policy versions into `blacklists`.
"""
import datetime
import json
from pymongo import MongoClient
from pymongo.errors import CollectionInvalid

import settings
from engine.scenario import generate_scenario
from db_seeder.dataset import build_dataset

TIMESERIES = ("telemetry", "flood_readings", "route_reports")
TS_OPTIONS = {"timeField": "timestamp", "metaField": "node_id", "granularity": "minutes"}
BATCH = 5000


def load_or_create_scenario(path=settings.SCENARIO_FILE, regenerate=False, seed=None):
    import os
    if not regenerate and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    sc = generate_scenario(seed=seed)
    save_scenario(sc, path)
    return sc


def save_scenario(sc, path=settings.SCENARIO_FILE):
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sc, f, indent=2)


def ensure_schema(db):
    """Create the time-series collections and indexes exactly like the parser does.
    A leftover NORMAL collection of the same name is replaced if it is empty (a normal collection
    cannot be converted); if it still holds data, stop and say how to fix it."""
    for name in TIMESERIES:
        info = next(iter(db.list_collections(filter={"name": name})), None)
        if info is not None and info.get("type") != "timeseries":
            if db[name].count_documents({}) == 0:
                db[name].drop()
                print(f"[seed-db] '{name}' was an empty normal collection, re-creating it as time-series")
                info = None
            else:
                raise SystemExit(f"[seed-db] collection '{name}' is a normal collection that holds data, but the parser "
                                 f"needs a time-series one. Run `clear-db --mode all` (drops everything, parser stopped "
                                 f"meanwhile), then seed again.")
        if info is None:
            try:
                db.create_collection(name, timeseries=dict(TS_OPTIONS))
            except CollectionInvalid:
                pass                                   # the parser created it a moment ago
    db.nodes.create_index([("node_id", 1)], unique=True)
    db.nodes.create_index([("last_seen", -1)])
    db.nodes.create_index([("is_seeded", 1)], sparse=True)
    db.route_changes.create_index([("node_id", 1), ("timestamp", -1)])
    db.route_changes.create_index([("timestamp", -1)])
    db.blacklists.create_index([("network", 1), ("v", 1), ("sequence", 1)], unique=True)
    db.blacklists.create_index([("network", 1), ("timestamp", -1)])
    for name in TIMESERIES:
        db[name].create_index([("timestamp", -1)])


def _insert(coll, docs):
    for i in range(0, len(docs), BATCH):
        coll.insert_many(docs[i:i + BATCH], ordered=False)


def seed_database(days=7, speed=2.0, regenerate=False, seed=None, db=None, scenario=None, end=None,
                  clear_first=True, clear_mqtt=True):
    sc = scenario or load_or_create_scenario(regenerate=regenerate, seed=seed)
    end = end or datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    start = end - datetime.timedelta(days=days)
    own_client = None
    if db is None:
        own_client = MongoClient(settings.DB_URI, serverSelectionTimeoutMS=5000)
        db = own_client[settings.DB_NAME]
    try:
        if clear_first:
            # Start from a clean slate: remove everything a previous seed or simulator run left behind.
            from db_clearer.db_clear import clear_seeded
            print("[seed-db] clearing previous seeded / simulated data first...")
            clear_seeded(db=db, mqtt_clear=clear_mqtt)
        else:
            existing = db.nodes.count_documents({"node_id": {"$in": [n["id"] for n in sc["nodes"]]}})
            if existing:
                raise SystemExit(f"[seed-db] {existing} of these nodes already exist. Run `clear-db --mode seeded` first.")
        print(f"[seed-db] building {days} days of history for {len(sc['nodes'])} nodes (gateway {sc['gateway']}, "
              f"reports {speed}x faster than real)...")
        ds = build_dataset(sc, start, days=days, speed=speed)
        ensure_schema(db)
        for name, docs in (("telemetry", ds.telemetry), ("flood_readings", ds.flood),
                           ("route_reports", ds.routes), ("route_changes", ds.changes),
                           ("blacklists", ds.blacklists)):
            _insert(db[name], docs)
            print(f"[seed-db]   {name}: {len(docs)}")
        _insert(db.nodes, ds.nodes)           # nodes last: a half-finished seed is not "seeded" yet
        print(f"[seed-db]   nodes: {len(ds.nodes)} (is_seeded: true)")
    finally:
        if own_client:
            own_client.close()
    sc["last_seed"] = {
        "start": start.isoformat(timespec="seconds"), "end": end.isoformat(timespec="seconds"),
        "days": days, "speed": speed, "gateway": sc["gateway"], "counts": ds.counts,
        "flood_profiles": ds.profiles,
        "link_events": [{**e, "start": int(e["start"]), "end": int(e["end"])} for e in ds.link_events],
        "reboots": [{"node": r["node"], "at": (start + datetime.timedelta(seconds=r["off"])).isoformat(timespec="seconds")}
                    for r in ds.reboots],
        "blacklist_changes": [{**b, "timestamp": b["timestamp"].isoformat(timespec="seconds")} for b in ds.blacklist_meta],
    }
    save_scenario(sc)
    print(f"[seed-db] done. Result recorded in {settings.SCENARIO_FILE}")
    return ds
