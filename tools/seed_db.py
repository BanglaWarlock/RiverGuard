"""
RiverGuard Historical Seeder
1. Clears any previous seeded records (leaving real hardware data intact).
2. Generates a fresh 11-node scenario (NODE-01..05 -> NODE-X <-> NODE-06..10).
3. Seeds 7 days of historical route reports (default: every 5 min) and
   cumulative node telemetry in the exact parser MongoDB schema.
4. Applies a realistic mid-week link blacklist so route history shows
   dynamic path recalculation.
5. Saves each node's exact final state into scenario.json so simulator.py
   continues seamlessly without sequence/counter resets.
"""

import datetime
import json
import os
import random
from pymongo import MongoClient

from db_clear import clear_seeded_only
from scenario_builder import (
    SCENARIO_FILE,
    RSSI_MIN,
    RSSI_MAX,
    SNR_MIN,
    SNR_MAX,
    cost_from,
    dijkstra,
    generate_scenario,
)

DB_URI = os.getenv("DB_URI", "mongodb://riverguard-mongo:27017")
DB_NAME = os.getenv("DB_NAME", "RiverGuard")


def _active_blacklist_at(timeline: list, ts: datetime.datetime, now: datetime.datetime) -> list:
    """Return active blacklisted edges at timestamp ts."""
    active_entry = None
    for entry in sorted(timeline, key=lambda x: x["sequence"]):
        entry_ts = now - datetime.timedelta(days=entry["day_offset"])
        if ts >= entry_ts:
            active_entry = entry
    return active_entry["edges"] if active_entry else []


def seed_database(days: int = 7, interval_min: int = 5):
    client = MongoClient(DB_URI, serverSelectionTimeoutMS=5000)
    db = client[DB_NAME]

    # Step 1: Wipe previous fake data only (real hardware data stays untouched)
    clear_seeded_only(db)

    # Step 2: Generate fresh topology + decision table
    scenario = generate_scenario()
    nodes = scenario["nodes"]
    links = scenario["links"]
    timeline = scenario["blacklist_timeline"]

    now = datetime.datetime.utcnow().replace(second=0, microsecond=0)
    start_ts = now - datetime.timedelta(days=days)
    step_delta = datetime.timedelta(minutes=interval_min)

    # Per-node cumulative counters (monotonic across the 7 days)
    state = {}
    for nid in nodes:
        state[nid] = {
            "telemetry_seq": 0,
            "topology_seq": 0,
            "uptime_minute": random.randint(10, 60),
            "tx_packets": random.randint(40, 100),
            "rx_packets": random.randint(35, 95),
            "tx_bytes": random.randint(1600, 4000),
            "rx_bytes": random.randint(1400, 3800),
            "sf": 9 if nid == "NODE-06" else 7,
            "last_seen": start_ts,
            "first_hop_rssi": None,
            "first_hop_snr": None,
            "link_count": 0,
        }

    # Walk forward in time from start_ts -> now
    cur = start_ts
    step_idx = 0
    tel_every_steps = max(1, 30 // interval_min)  # Telemetry every ~30 min

    route_batch = []
    tel_batch = []

    print(f"[seed-db] Seeding {days} days at {interval_min}-min cadence for {len(nodes)} nodes...")

    while cur <= now:
        banned = {frozenset(e) for e in _active_blacklist_at(timeline, cur, now)}

        # Build instantaneous directional adjacency with realistic RSSI/SNR jitter
        adj = {}
        for link in links:
            if frozenset((link["a"], link["b"])) in banned:
                continue
            for src, dst, base in (
                (link["a"], link["b"], link["ab"]),
                (link["b"], link["a"], link["ba"]),
            ):
                ri = round(max(RSSI_MIN, min(RSSI_MAX, base["rssi"] + random.gauss(0, 1.8))), 1)
                sn = round(max(SNR_MIN, min(SNR_MAX, base["snr"] + random.gauss(0, 0.5))), 1)
                adj.setdefault(src, []).append((dst, cost_from(ri, sn), ri, sn))

        # 1. Route report for every node at this tick
        for nid in nodes:
            st = state[nid]
            st["topology_seq"] += 1
            st["uptime_minute"] += interval_min
            st["last_seen"] = cur

            routes = dijkstra(adj, nid)
            table = []
            for dest in sorted(routes.keys()):
                info = routes[dest]
                fh = info["next_hop"]
                edge = next((e for e in adj.get(nid, []) if e[0] == fh), None)
                table.append({
                    "d": dest,
                    "n": fh,
                    "h": info["hops"],
                    "c": info["cost"],
                    "l": edge[1] if edge else None,
                    "ri": edge[2] if edge else None,
                    "sn": edge[3] if edge else None,
                    "p": ">".join(info["path"]),
                    "a": random.randint(120, 2200),
                    "q": random.randint(10, 48),
                })

            first_hop = next((r for r in table if r.get("ri") is not None), None)
            st["link_count"] = len(table)
            st["first_hop_rssi"] = first_hop["ri"] if first_hop else None
            st["first_hop_snr"] = first_hop["sn"] if first_hop else None

            route_batch.append({
                "node_id": nid,
                "payload": {
                    "s": st["topology_seq"],
                    "g": st["uptime_minute"] * 60000,
                    "r": table,
                },
                "timestamp": cur,
            })

        # 2. Periodic node telemetry every ~30 minutes
        if step_idx % tel_every_steps == 0:
            for nid in nodes:
                st = state[nid]
                st["telemetry_seq"] += 1
                sent = random.randint(4, 10)
                st["tx_packets"] += sent
                st["rx_packets"] += int(sent * random.uniform(0.90, 0.99))
                st["tx_bytes"] += sent * 42
                st["rx_bytes"] += int(sent * 40)

                tel_batch.append({
                    "node_id": nid,
                    "payload": {
                        "node": nid,
                        "uptime_minute": st["uptime_minute"],
                        "sequence": st["telemetry_seq"],
                        "tx_packets": st["tx_packets"],
                        "rx_packets": st["rx_packets"],
                        "tx_bytes": st["tx_bytes"],
                        "rx_bytes": st["rx_bytes"],
                        "sf": st["sf"],
                    },
                    "timestamp": cur,
                })

        # Flush in chunks to keep RAM tiny
        if len(route_batch) >= 2000:
            db.route_reports.insert_many(route_batch)
            route_batch.clear()
        if len(tel_batch) >= 2000:
            db.telemetry.insert_many(tel_batch)
            tel_batch.clear()

        cur += step_delta
        step_idx += 1

    if route_batch:
        db.route_reports.insert_many(route_batch)
    if tel_batch:
        db.telemetry.insert_many(tel_batch)

    # 3. Seed blacklist history + current_blacklist (strict contract keys only)
    for entry in sorted(timeline, key=lambda x: x["sequence"]):
        ts_bl = now - datetime.timedelta(days=entry["day_offset"])
        db.blacklists.insert_one({
            "v": entry["v"],
            "sequence": entry["sequence"],
            "edges": entry["edges"],
            "timestamp": ts_bl,
        })

    if timeline:
        latest = max(timeline, key=lambda x: x["sequence"])
        db.current_blacklist.update_one(
            {"_id": "active"},
            {"$set": {
                "v": latest["v"],
                "sequence": latest["sequence"],
                "edges": latest["edges"],
                "received": now - datetime.timedelta(days=latest["day_offset"]),
            }},
            upsert=True,
        )

    # 4. Upsert latest mesh_nodes snapshots (identical to parser output)
    for nid, st in state.items():
        db.mesh_nodes.update_one(
            {"node_id": nid},
            {
                "$set": {
                    "last_seen": st["last_seen"],
                    "telemetry_seq": st["telemetry_seq"],
                    "uptime_minute": st["uptime_minute"],
                    "sf": st["sf"],
                    "tx_packets": st["tx_packets"],
                    "rx_packets": st["rx_packets"],
                    "tx_bytes": st["tx_bytes"],
                    "rx_bytes": st["rx_bytes"],
                    "topology_seq": st["topology_seq"],
                    "link_count": st["link_count"],
                    "first_hop_rssi": st["first_hop_rssi"],
                    "first_hop_snr": st["first_hop_snr"],
                },
                "$setOnInsert": {
                    "node_id": nid,
                    "first_seen": start_ts,
                },
            },
            upsert=True,
        )

    # 5. Write exact handoff state back to scenario.json for simulator.py
    handoff = {}
    for nid, st in state.items():
        copy_st = dict(st)
        copy_st["last_seen"] = st["last_seen"].isoformat() + "Z"
        handoff[nid] = copy_st

    scenario["simulator_handoff"] = handoff
    with open(SCENARIO_FILE, "w", encoding="utf-8") as f:
        json.dump(scenario, f, indent=2)

    print(f"[seed-db] Complete! Seeded {step_idx} route intervals across {len(nodes)} nodes.")
    print(f"[seed-db] Handoff state saved to {SCENARIO_FILE} for simulator.")