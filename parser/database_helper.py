"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Every database operation, one small function each.
Enforces monotonic sequence ordering on live mesh_nodes state so lagging workers
or secondary parser instances never overwrite newer snapshots.
"""

import datetime
from pymongo.errors import DuplicateKeyError
import state


def _db():
    return state.state["db"]


def utcnow():
    return datetime.datetime.utcnow()


def _is_newer_or_reboot(existing, incoming_seq, seq_field, now, uptime_minute=None, reboot_gap_sec=120):
    """Return True if incoming_seq should supersede the stored sequence."""
    if incoming_seq is None:
        return True
    if not existing or existing.get(seq_field) is None:
        return True

    stored_seq = existing[seq_field]
    if incoming_seq > stored_seq:
        return True
    if incoming_seq == stored_seq:
        return False

    # incoming_seq < stored_seq: accept only if the node rebooted and reset its counter
    last_seen = existing.get("last_seen")
    if isinstance(last_seen, datetime.datetime):
        if (now - last_seen).total_seconds() > reboot_gap_sec:
            return True

    if uptime_minute is not None and existing.get("uptime_minute") is not None:
        if uptime_minute + 1 < existing["uptime_minute"]:
            return True

    if incoming_seq <= 2 and stored_seq >= 10:
        return True

    return False


def upsert_mesh_node_from_telemetry(node_id, payload, now):
    """Update live node state from telemetry if sequence is newer (or rebooted).
    Returns True if live state advanced, False if packet was stale/out-of-order."""
    seq = payload.get("sequence")
    uptime = payload.get("uptime_minute")
    set_fields = {
        "last_seen": now,
        "telemetry_seq": seq,
        "uptime_minute": uptime,
        "sf": payload.get("sf"),
        "tx_packets": payload.get("tx_packets"),
        "rx_packets": payload.get("rx_packets"),
        "tx_bytes": payload.get("tx_bytes"),
        "rx_bytes": payload.get("rx_bytes"),
    }

    existing = _db().mesh_nodes.find_one(
        {"node_id": node_id},
        {"telemetry_seq": 1, "uptime_minute": 1, "last_seen": 1},
    )
    if not _is_newer_or_reboot(existing, seq, "telemetry_seq", now, uptime_minute=uptime, reboot_gap_sec=90):
        return False

    is_reboot = (
        existing is not None
        and existing.get("telemetry_seq") is not None
        and seq is not None
        and seq < existing["telemetry_seq"]
    )

    filt = {"node_id": node_id}
    if seq is not None and not is_reboot:
        filt["$or"] = [
            {"telemetry_seq": {"$lt": seq}},
            {"telemetry_seq": {"$exists": False}},
            {"telemetry_seq": None},
        ]

    try:
        res = _db().mesh_nodes.update_one(
            filt,
            {"$set": set_fields, "$setOnInsert": {"node_id": node_id, "first_seen": now}},
            upsert=True,
        )
        return res.modified_count > 0 or res.upserted_id is not None
    except DuplicateKeyError:
        return False


def upsert_mesh_node_from_route(node_id, payload, now):
    """Update live node state from route report if sequence is newer (or rebooted).
    Returns True if live state advanced, False if packet was stale/out-of-order."""
    seq = payload.get("s")
    routes = payload.get("r", [])
    first_hop = next((r for r in routes if r.get("ri") is not None), None)
    set_fields = {
        "last_seen": now,
        "topology_seq": seq,
        "link_count": len(routes),
        "first_hop_rssi": first_hop.get("ri") if first_hop else None,
        "first_hop_snr": first_hop.get("sn") if first_hop else None,
    }

    existing = _db().mesh_nodes.find_one(
        {"node_id": node_id},
        {"topology_seq": 1, "last_seen": 1},
    )
    if not _is_newer_or_reboot(existing, seq, "topology_seq", now, reboot_gap_sec=120):
        return False

    is_reboot = (
        existing is not None
        and existing.get("topology_seq") is not None
        and seq is not None
        and seq < existing["topology_seq"]
    )

    filt = {"node_id": node_id}
    if seq is not None and not is_reboot:
        filt["$or"] = [
            {"topology_seq": {"$lt": seq}},
            {"topology_seq": {"$exists": False}},
            {"topology_seq": None},
        ]

    try:
        res = _db().mesh_nodes.update_one(
            filt,
            {"$set": set_fields, "$setOnInsert": {"node_id": node_id, "first_seen": now}},
            upsert=True,
        )
        return res.modified_count > 0 or res.upserted_id is not None
    except DuplicateKeyError:
        return False

def insert_telemetry(node_id, payload, now):
    """Archive one telemetry message verbatim."""
    _db().telemetry.insert_one({
        "node_id": node_id,
        "payload": payload,
        "timestamp": now,
    })


def insert_route_report(node_id, payload, now):
    """Archive one route report verbatim."""
    _db().route_reports.insert_one({
        "node_id": node_id,
        "payload": payload,
        "timestamp": now,
    })


def insert_blacklist(payload, now):
    """Store one policy version AND update the active-policy document."""
    _db().blacklists.insert_one({
        "v": payload.get("v"),
        "sequence": payload.get("sequence"),
        "edges": payload.get("edges", []),
        "timestamp": now,
    })
    _db().current_blacklist.update_one(
        {"_id": "active"},
        {"$set": {
            "v": payload.get("v"),
            "sequence": payload.get("sequence"),
            "edges": payload.get("edges", []),
            "received": now,
        }},
        upsert=True,
    )


def blacklist_exists(payload):
    """True if this exact version is already stored."""
    return _db().blacklists.find_one({
        "v": payload.get("v"),
        "sequence": payload.get("sequence"),
    }) is not None


def get_current_blacklist():
    """The active policy, or None if none has been published."""
    return _db().current_blacklist.find_one({"_id": "active"})