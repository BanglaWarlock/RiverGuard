"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Every database operation, one small function each. No MQTT, no Redis here.

Two kinds of writes, deliberately different:

  HISTORY  (telemetry, flood_readings, route_reports -> time-series)
           Append-only. Every message that arrives is stored, even if it is
           late or out of order, so the record is complete.

  LIVE STATE (nodes)
           One document per node, overwritten in place. A stale/out-of-order
           message must never overwrite a newer one, so each update is guarded
           by the message's sequence number (see _is_newer_or_reboot).
           The guard is evaluated by MongoDB itself inside the update filter,
           so several workers or parser instances cannot race each other.

  Derived:   route_changes (what changed in a node's routing table) and
             blacklists   (one row per policy version, per network).

Timestamps: the parser stamps MQTT ARRIVAL time (naive UTC). The nodes do not
send a trustworthy clock, so measurement time is not known.
"""
import datetime
from pymongo.errors import DuplicateKeyError
import state


def _db():
    return state.state["db"]


def utcnow():
    """Naive UTC datetime. BSON dates are UTC and pymongo returns them naive,
    so every timestamp in this system stays naive-UTC for safe comparison."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- small helpers

def _as_int(value):
    """int or None (bool is not a number here)."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _as_num(value):
    """int/float or None."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _valid_gps(lat, lng):
    """(lat, lng) if both are real coordinates, else None.
    (0, 0) is treated as 'no fix': it is the value GPS modules report before
    they have locked on, and it is in the Atlantic Ocean."""
    lat, lng = _as_num(lat), _as_num(lng)
    if lat is None or lng is None:
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    if lat == 0 and lng == 0:
        return None
    return lat, lng


def _dig(doc, path):
    """doc['a']['b'] for the path 'a.b'; None if anything on the way is missing."""
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _history_fields(payload):
    """Verbatim copy of a payload for a history row.
    Dropped: 'node' (already stored as the time-series metaField node_id),
    plus keys that would collide with ours or that MongoDB rejects. Unknown
    extra fields are KEPT, so firmware can add fields without a parser change."""
    return {
        k: v for k, v in payload.items()
        if isinstance(k, str)
        and k not in ("node", "node_id", "timestamp")
        and not k.startswith("$")
        and "." not in k
    }


# ---------------------------------------------------------------- stale guard

def _is_newer_or_reboot(existing, incoming_seq, seq_field, now,
                        uptime_minute=None, reboot_gap_sec=120, seen_field="last_seen"):
    """Should this message advance the node's live state?

    True  : sequence is newer, or unknown, or the node evidently rebooted
            (its counter restarts from a small number).
    False : same or older sequence = duplicate or late arrival; history still
            keeps it, but live state must not go backwards.
    """
    if incoming_seq is None:
        return True
    stored_seq = _dig(existing, seq_field)
    if stored_seq is None:
        return True
    if incoming_seq > stored_seq:
        return True
    if incoming_seq == stored_seq:
        return False
    # incoming_seq < stored_seq: only accept if the node rebooted and reset its counter
    last_seen = _dig(existing, seen_field)
    if isinstance(last_seen, datetime.datetime):
        if (now - last_seen).total_seconds() > reboot_gap_sec:
            return True
    stored_uptime = _dig(existing, "uptime_minute")
    if uptime_minute is not None and stored_uptime is not None:
        if uptime_minute + 1 < stored_uptime:
            return True
    if incoming_seq <= 2 and stored_seq >= 10:
        return True
    return False


def _advance_node(node_id, seq_field, seq, set_fields, now, uptime_minute=None,
                  reboot_gap_sec=120, seen_field="last_seen", extra_projection=()):
    """Guarded upsert of one node's live state.

    Returns (advanced, existing): advanced is True if the node document
    changed; existing is the document as it was BEFORE the update (only the
    projected fields), which callers use to compute diffs.
    """
    projection = {seq_field: 1, seen_field: 1, "uptime_minute": 1}
    for field in extra_projection:
        projection[field] = 1
    existing = _db().nodes.find_one({"node_id": node_id}, projection)

    if not _is_newer_or_reboot(existing, seq, seq_field, now, uptime_minute,
                               reboot_gap_sec, seen_field):
        return False, existing

    stored_seq = _dig(existing, seq_field)
    is_reboot = stored_seq is not None and seq is not None and seq < stored_seq

    # The filter repeats the sequence check so MongoDB decides atomically.
    filt = {"node_id": node_id}
    if seq is not None and not is_reboot:
        filt["$or"] = [
            {seq_field: {"$lt": seq}},
            {seq_field: {"$exists": False}},
            {seq_field: None},
        ]
    try:
        res = _db().nodes.update_one(
            filt,
            {"$set": set_fields, "$setOnInsert": {"node_id": node_id, "first_seen": now}},
            upsert=True,
        )
        return (res.modified_count > 0 or res.upserted_id is not None), existing
    except DuplicateKeyError:
        # Lost a race: someone wrote a newer sequence between our read and write.
        return False, existing


# ---------------------------------------------------------------- telemetry

def insert_telemetry(node_id, payload, now):
    """Append one telemetry message to history."""
    _db().telemetry.insert_one({**_history_fields(payload), "node_id": node_id, "timestamp": now})


def update_node_telemetry(node_id, payload, now):
    """Update the node's live network counters. True if live state advanced."""
    seq = _as_int(payload.get("sequence"))
    uptime = _as_int(payload.get("uptime_minute"))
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
    advanced, _ = _advance_node(node_id, "telemetry_seq", seq, set_fields, now,
                                uptime_minute=uptime, reboot_gap_sec=90)
    return advanced


# ---------------------------------------------------------------- routes

def insert_route_report(node_id, payload, now):
    """Append one raw route report to history (verbatim)."""
    _db().route_reports.insert_one({**_history_fields(payload), "node_id": node_id, "timestamp": now})


def _route_map(routes):
    """The 'shape' of a routing table: {destination: {n, h, p}}.
    Deliberately EXCLUDES the values that change every report (RSSI, SNR,
    costs, 'ms since heard'), so only genuine topology changes show up."""
    out = {}
    for r in routes or []:
        if isinstance(r, dict) and isinstance(r.get("d"), str):
            out[r["d"]] = {"n": r.get("n"), "h": r.get("h"), "p": r.get("p")}
    return out


def _build_route_change(node_id, seq, new_routes, prev_routes, now):
    """A route_changes document, or None if the topology is unchanged.
    prev_routes None means this node has no earlier report -> 'baseline'."""
    new_map = _route_map(new_routes)
    if prev_routes is None:
        kind, added, removed, rerouted = "baseline", sorted(new_map), [], []
    else:
        old_map = _route_map(prev_routes)
        added = sorted(set(new_map) - set(old_map))
        removed = sorted(set(old_map) - set(new_map))
        rerouted = [
            {"d": d, "from": old_map[d], "to": new_map[d]}
            for d in sorted(set(new_map) & set(old_map))
            if new_map[d] != old_map[d]
        ]
        if not (added or removed or rerouted):
            return None
        kind = "change"
    return {
        "node_id": node_id,
        "timestamp": now,
        "s": seq,
        "kind": kind,                 # "baseline" (first report seen) or "change"
        "map": [{"d": d, **new_map[d]} for d in sorted(new_map)],   # full table after the change
        "added": added,               # destinations that appeared
        "removed": removed,           # destinations that disappeared (contact lost)
        "rerouted": rerouted,         # destinations whose next hop / hops / path changed
    }


def update_node_route(node_id, payload, now):
    """Update the node's live routing view.
    Returns (advanced, change): change is a route_changes document to insert
    (or None). It is computed here, against the table stored BEFORE this
    update, and inserted by the caller as a separate retried step."""
    seq = _as_int(payload.get("s"))
    routes = payload.get("r")
    if not isinstance(routes, list):
        routes = []
    first_hop = next((r for r in routes if isinstance(r, dict) and r.get("ri") is not None), None)
    set_fields = {
        "last_seen": now,
        "topology_seq": seq,
        "link_count": len(routes),
        "first_hop_rssi": first_hop.get("ri") if first_hop else None,
        "first_hop_snr": first_hop.get("sn") if first_hop else None,
        "routes_latest": {"s": seq, "g": payload.get("g"), "r": routes, "at": now},
    }
    advanced, existing = _advance_node(node_id, "topology_seq", seq, set_fields, now,
                                        reboot_gap_sec=120, extra_projection=("routes_latest.r",))
    if not advanced:
        return False, None
    prev = _dig(existing, "routes_latest.r")
    change = _build_route_change(node_id, seq, routes, prev if isinstance(prev, list) else None, now)
    return True, change


def insert_route_change(change):
    """Append one topology change to the change log."""
    _db().route_changes.insert_one(change)


# ---------------------------------------------------------------- flood data

def insert_flood_reading(node_id, payload, now):
    """Append one flood reading to history (verbatim, including lat/lng)."""
    _db().flood_readings.insert_one({**_history_fields(payload), "node_id": node_id, "timestamp": now})


def update_node_flood(node_id, payload, now):
    """Update the node's live flood readings and, if it has a GPS fix, its
    location. A reading WITHOUT a fix never erases the last known location.
    True if live state advanced."""
    seq = _as_int(payload.get("sequence"))
    set_fields = {
        "last_seen": now,
        "flood": {
            "sequence": seq,
            "wl_mm": _as_num(payload.get("wl_mm")),
            "rain_mmph": _as_num(payload.get("rain_mmph")),
            "temp_c": _as_num(payload.get("temp_c")),
            "hum_pct": _as_num(payload.get("hum_pct")),
            "at": now,
        },
    }
    gps = _valid_gps(payload.get("lat"), payload.get("lng"))
    if gps is not None:
        set_fields["location"] = {"lat": gps[0], "lng": gps[1], "at": now}
    advanced, _ = _advance_node(node_id, "flood.sequence", seq, set_fields, now,
                                reboot_gap_sec=90, seen_field="flood.at")
    return advanced


# ---------------------------------------------------------------- blacklist

def _clean_edges(edges):
    """Keep only well-formed [nodeA, nodeB] pairs."""
    if not isinstance(edges, list):
        return []
    return [[e[0], e[1]] for e in edges if isinstance(e, (list, tuple)) and len(e) == 2]


def insert_blacklist(network, payload, now):
    """Store one policy version. Idempotent: the unique key is
    (network, v, sequence), so retained-message redelivery, a parser restart,
    or several parser instances never create duplicates.
    Returns True only if this version was newly stored."""
    key = {"network": network, "v": payload.get("v"), "sequence": payload.get("sequence")}
    try:
        res = _db().blacklists.update_one(
            key,
            {"$setOnInsert": {"edges": _clean_edges(payload.get("edges")), "timestamp": now}},
            upsert=True,
        )
    except DuplicateKeyError:
        return False
    return res.upserted_id is not None