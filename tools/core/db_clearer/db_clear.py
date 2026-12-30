"""
Two clearers.

  clear_seeded  removes ONLY seeded data:
                  1. finds the seeded nodes (nodes.is_seeded, plus the ids in scenario.json),
                  2. deletes their history and route_changes by node_id (the time-series metaField),
                  3. deletes the seeded network's blacklists,
                  4. deletes the node documents LAST, so an interrupted clear can simply be re-run.
  clear_all     drops every collection in the database (--keep-collections: only empties the RiverGuard ones).

clear_all DROPS every collection: a normal collection can never be converted to time-series, so emptying
is not enough after a schema change. The parser must be stopped meanwhile (a drop while it runs would let its
next insert re-create the collection as a NORMAL one); the wrapper scripts stop it for you. The parser or the
seeder then re-creates the time-series collections.

Both also clear the retained blacklist topics on the broker, so a restarted parser does not replay them.
"""
import json
import os
import time

import paho.mqtt.client as mqtt
from pymongo import MongoClient

import settings

HISTORY = ("telemetry", "flood_readings", "route_reports", "route_changes")
ALL_COLLECTIONS = HISTORY + ("blacklists", "nodes")


def _scenario_ids():
    if os.path.exists(settings.SCENARIO_FILE):
        with open(settings.SCENARIO_FILE, encoding="utf-8") as f:
            sc = json.load(f)
        return [n["id"] for n in sc["nodes"]], sc.get("network", settings.SEED_NETWORK)
    return [], settings.SEED_NETWORK


def clear_retained(networks, include_legacy=False):
    """Publish an empty retained message on each blacklist topic (that removes the retained one)."""
    topics = [f"mesh/control/{n}/blacklist" for n in networks]
    if include_legacy:
        topics.append("mesh/control/blacklist")
    if not topics:
        return
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="riverguard-tools-clear")
    try:
        client.connect(settings.MQTT_BROKER, settings.MQTT_PORT, keepalive=10)
        client.loop_start()
        for t in topics:
            client.publish(t, b"", qos=1, retain=True).wait_for_publish(timeout=5)
            print(f"[clear-db] cleared retained topic {t}")
        time.sleep(0.2)
    except Exception as e:      # the broker being down must not block a database clear
        print(f"[clear-db] could not clear retained topics ({e}); do it later or restart the broker")
    finally:
        client.loop_stop()
        client.disconnect()


def clear_seeded(db=None, flagged_only=False, mqtt_clear=True):
    own = None
    if db is None:
        own = MongoClient(settings.DB_URI, serverSelectionTimeoutMS=5000)
        db = own[settings.DB_NAME]
    try:
        ids = {d["node_id"] for d in db.nodes.find({"is_seeded": True}, {"node_id": 1})}
        scenario_ids, network = _scenario_ids()
        if not flagged_only:
            ids |= set(scenario_ids)
        ids = sorted(ids)
        if not ids:
            print("[clear-db] no seeded nodes found, nothing to do")
        else:
            print(f"[clear-db] seeded nodes: {', '.join(ids)}")
            for name in HISTORY:
                res = db[name].delete_many({"node_id": {"$in": ids}})
                print(f"[clear-db]   {name}: {res.deleted_count} deleted")
            res = db.blacklists.delete_many({"network": network})
            print(f"[clear-db]   blacklists ({network}): {res.deleted_count} deleted")
            res = db.nodes.delete_many({"node_id": {"$in": ids}})
            print(f"[clear-db]   nodes: {res.deleted_count} deleted")
        if mqtt_clear:
            clear_retained([network])
    finally:
        if own:
            own.close()


def clear_all(db=None, mqtt_clear=True, keep_collections=False):
    """Reset the whole database. By default every collection is DROPPED (including old-schema ones such as
    mesh_nodes), so the parser / seeder re-create the history collections as time-series with fresh indexes.
    The wrapper scripts stop the parser first; do the same if you call this by hand.
    keep_collections=True only empties the known RiverGuard collections and keeps their structure."""
    own = None
    if db is None:
        own = MongoClient(settings.DB_URI, serverSelectionTimeoutMS=5000)
        db = own[settings.DB_NAME]
    try:
        networks = set(db.blacklists.distinct("network"))
        networks.add(_scenario_ids()[1])
        if keep_collections:
            for name in ALL_COLLECTIONS:
                res = db[name].delete_many({})
                print(f"[clear-db]   {name}: {res.deleted_count} deleted")
        else:
            names = [n for n in db.list_collection_names() if not n.startswith("system.")]
            for name in sorted(names):
                db[name].drop()
                print(f"[clear-db]   {name}: dropped")
            if not names:
                print("[clear-db]   database was already empty")
        if mqtt_clear:
            clear_retained(sorted(n for n in networks if n), include_legacy=True)
    finally:
        if own:
            own.close()
