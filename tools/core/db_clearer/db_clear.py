"""
RiverGuard Database Cleaner
  --seeded : Removes ONLY seeded records listed in scenario.json
  --all    : Drops the entire RiverGuard database
"""

import os
import time
import paho.mqtt.client as mqtt
from pymongo import MongoClient

from db_seeder.scenario_builder import SCENARIO_FILE, load_scenario

DB_URI = os.getenv("DB_URI", "mongodb://riverguard-mongo:27017")
DB_NAME = os.getenv("DB_NAME", "RiverGuard")
MQTT_BROKER = os.getenv("MQTT_BROKER", "riverguard-eclipse")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
BLACKLIST_TOPIC = "mesh/control/blacklist"


def _make_mqtt_client():
    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except AttributeError:
        return mqtt.Client()


def clear_retained_blacklist():
    try:
        client = _make_mqtt_client()
        client.connect(MQTT_BROKER, MQTT_PORT, 15)
        client.loop_start()
        info = client.publish(BLACKLIST_TOPIC, payload=b"", qos=1, retain=True)
        info.wait_for_publish(timeout=5.0)
        time.sleep(0.2)
        client.loop_stop()
        client.disconnect()
        print(f"[clear-db] Unset retained MQTT topic '{BLACKLIST_TOPIC}' on {MQTT_BROKER}")
    except Exception as e:
        print(f"[clear-db] Warning: could not reach MQTT broker ({e}) - skipping retain unset.")


def clear_seeded_only(db):
    if not os.path.exists(SCENARIO_FILE):
        print("[clear-db] No scenario.json manifest found - nothing seeded to remove.")
        return

    scenario = load_scenario()
    seeded_nodes = scenario.get("nodes", [])
    seeded_seqs = [b["sequence"] for b in scenario.get("blacklist_timeline", [])]

    if seeded_nodes:
        r_nodes = db.mesh_nodes.delete_many({"node_id": {"$in": seeded_nodes}})
        r_tel = db.telemetry.delete_many({"node_id": {"$in": seeded_nodes}})
        r_rts = db.route_reports.delete_many({"node_id": {"$in": seeded_nodes}})
        print(
            f"[clear-db] Removed seeded records for {len(seeded_nodes)} nodes: "
            f"{r_nodes.deleted_count} mesh_nodes, {r_tel.deleted_count} telemetry, "
            f"{r_rts.deleted_count} route_reports."
        )

    if seeded_seqs:
        r_bl = db.blacklists.delete_many({"sequence": {"$in": seeded_seqs}})
        active = db.current_blacklist.find_one({"_id": "active"})
        if active and active.get("sequence") in seeded_seqs:
            db.current_blacklist.delete_one({"_id": "active"})
            clear_retained_blacklist()
        print(f"[clear-db] Removed {r_bl.deleted_count} seeded blacklist entries.")


def clear_all(db, client):
    client.drop_database(DB_NAME)
    print(f"[clear-db] Dropped entire database '{DB_NAME}'.")
    clear_retained_blacklist()


def run_clear(mode: str = "seeded"):
    client = MongoClient(DB_URI, serverSelectionTimeoutMS=5000)
    db = client[DB_NAME]
    if mode == "all":
        clear_all(db, client)
    else:
        clear_seeded_only(db)