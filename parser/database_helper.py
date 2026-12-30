"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Every database operation, one function each.

Types of writes:

  HISTORY  (telemetry, flood_readings, route_reports -> time-series)
           Append-only. Every message that arrives is stored, even if it is
           late or out of order, so the record is complete.

  LIVE STATE (nodes)
           One document per node, overwritten in place. A stale/out-of-order
           message must never overwrite a newer one, each update is guarded
           by the message's sequence number.
           The guard is evaluated by MongoDB itself inside the update filter,
           so several workers or parser instances cannot race each other.

  Derived:   route_changes (what changed in a node's routing table) and
             blacklists   (one row per policy version, per network).

Timestamps: the parser stamps MQTT ARRIVAL time (UTC). 
"""

import datetime
from pymongo.errors import DuplicateKeyError
import state

def _db():
    """ Returns the database instance"""
    return state.state["db"]

def utcnow():
    """ UTC datetime. """
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

# helpers

def _as_int(value):
    """ Converts to int else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None

def _as_num(value):
    """ Converts to int/float else None."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

def _valid_gps(lat, lng):
    """ Verifies that lat/lng are valid GPS coordinates. 
    Returns (lat, lng) or None.
    (0,0) is treated as invalid, because it is a common default for no fix.
    """
    lat, lng = _as_num(lat), _as_num(lng)
    if lat is None or lng is None:
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    if lat == 0 and lng == 0:
        return None
    return lat, lng

def _dig(doc, path):
    """ Safely retrieve a nested dictionary value using a dot-separated path 
     (e.g., 'network.gateway.flood.water_level_mm' from node document).

    Traverses `node document` key by key and returns the target value, or None if any
    intermediate key is missing or not a dictionary.
    """
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur

def _history_fields(payload):
    """ Filters fields for time-series history collections.
        Unknown extra fields are KEPT, so firmware can add fields without a parser change."""
    return {
        k: v for k, v in payload.items()
        
        if isinstance(k, str) # has to be a string key
        and k not in ("node", "node_id", "timestamp") # reserved for parser use
        and not k.startswith("$") # reserved for MongoDB use, prevents injection attacks
        and "." not in k # reserved for MongoDB use, prevents injection attacks
    }


# stale guard

def _is_newer_or_reboot(existing, incoming_seq, seq_field, now,
                        uptime_minute=None, reboot_gap_sec=120, seen_field="last_seen"):
    """Should this message advance the node's live state?

    True  : sequence is newer, or unknown, or the node evidently rebooted
            (its counter restarts from a small number).
    False : same or older sequence = duplicate or late arrival; history still
            keeps it, but live state must not go backwards.
    """
    # if packet dont track sequence always accept
    if incoming_seq is None:
        return True
    
    # if new, accept it
    # its new because no data on it yet
    stored_seq = _dig(existing, seq_field)
    if stored_seq is None:
        return True
    
    # normal case, forward progress
    if incoming_seq > stored_seq:
        return True
    
    # same sequence, possible duplicate from hardware or QoS 1
    if incoming_seq == stored_seq:
        return False
    
    # incoming_seq < stored_seq: only accept if the node rebooted and reset its counter
    # check if its over the threshold time since last seen
    last_seen = _dig(existing, seen_field)
    if isinstance(last_seen, datetime.datetime):
        if (now - last_seen).total_seconds() > reboot_gap_sec:
            return True
    
    # compare when it was last seen
    stored_uptime = _dig(existing, "uptime_minute") # grab the stored uptime
    if uptime_minute is not None and stored_uptime is not None:
        if uptime_minute + 1 < stored_uptime: #uptime from node is lower than stored, it rebooted, 1 minute buffer
            return True
    
    # last clue is incoming sequence is much smaller than the stored sequence
    if incoming_seq <= 3 and stored_seq >= 10:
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

    # Repeat check done by MongoDB atomically.
    # Create filter for updating document
    filt = {"node_id": node_id} # where the node id matches AND
    if seq is not None and not is_reboot: # use these condition if it there is a sequence and it isnt a reboot
        filt["$or"] = [  # either 
            {seq_field: {"$lt": seq}}, # sequence field is Less Than incoming sequence OR
            {seq_field: {"$exists": False}}, # sequence field does not exist (first time seeing this node) OR
            {seq_field: None}, # sequence field is null (failed save from previous)
        ]
    try:
        res = _db().nodes.update_one( # update document
            filt, # witht he matching filter
            # set overwrites teh fields
            # setOnInsert sets the node_id and first_seen if it is a new document
            {"$set": set_fields, "$setOnInsert": {"node_id": node_id, "first_seen": now}},
            upsert=True, # if no document matches the filter, insert a new one
        )
        # if more than 0 documents were modified or a new document was inserted, return True
        return (res.modified_count > 0 or res.upserted_id is not None), existing
    except DuplicateKeyError: 
        # due to upsert, a late update will try to recreate a new document
        # the node id index prevents this by giving this error
        # in this algorithm this is a race condition and the document was already updated by another thread 
        return False, existing


# telemetry

def insert_telemetry(node_id, payload, now):
    """Append one telemetry message to history. """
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


# routes

def insert_route_report(node_id, payload, now):
    """Append one raw route report to history."""
    _db().route_reports.insert_one({**_history_fields(payload), "node_id": node_id, "timestamp": now})


def _route_map(routes):
    """ The 'shape' of a routing table: {destination: {n, h, p}}.
        EXCLUDES the values that change every report (RSSI, SNR,
        costs, 'ms since heard'), so only topology changes show up."""
    out = {}
    for r in routes or []:
        if isinstance(r, dict) and isinstance(r.get("d"), str):
            out[r["d"]] = {"n": r.get("n"), "h": r.get("h"), "p": r.get("p")}
    return out


def _build_route_change(node_id, seq, new_routes, prev_routes, now):
    """A route_changes document, or None if the topology is unchanged.
    prev_routes None means this node has no earlier report -> 'baseline'."""
    new_map = _route_map(new_routes)
    if prev_routes is None: # first report seen for this node, so everything is new
        kind, added, removed, rerouted = "baseline", sorted(new_map), [], []
    else:
        old_map = _route_map(prev_routes)
        added = sorted(set(new_map) - set(old_map)) # what new route is added
        removed = sorted(set(old_map) - set(new_map)) # what old route is removed
        rerouted = [ # any changes to next hop, hop count and path
            {"d": d, "from": old_map[d], "to": new_map[d]}
            for d in sorted(set(new_map) & set(old_map))
            if new_map[d] != old_map[d]
        ]
        if not (added or removed or rerouted):
            return None # no change in topology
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
    (or None). It is computed against the table stored BEFORE this
    update, and inserted by the caller as a separate retried step."""
    seq = _as_int(payload.get("s")) # grab sequence number 
    routes = payload.get("r")
    if not isinstance(routes, list):
        routes = [] # if route field is missing work with empty list
    set_fields = {
        "last_seen": now,
        "topology_seq": seq,
        "link_count": len(routes),
        "routes_latest": {"s": seq, "g": payload.get("g"), "r": routes, "at": now},
    }
    advanced, existing = _advance_node(node_id, "topology_seq", seq, set_fields, now,
                                        reboot_gap_sec=120, seen_field="routes_latest.at",
                                        extra_projection=("routes_latest.r",))
    if not advanced:
        return False, None
    prev = _dig(existing, "routes_latest.r")
    change = _build_route_change(node_id, seq, routes, prev if isinstance(prev, list) else None, now)
    return True, change

def insert_route_change(change):
    """Append one topology change to the change log."""
    _db().route_changes.insert_one(change)

# flood data

def insert_flood_reading(node_id, payload, now):
    """Append one flood reading to history."""
    _db().flood_readings.insert_one({**_history_fields(payload), "node_id": node_id, "timestamp": now})


def update_node_flood(node_id, payload, now):
    """Update the node's live flood readings. 
    A reading WITHOUT a fix never erases the last known location.
    True if live state advanced."""
    seq = _as_int(payload.get("sequence"))
    gps = _valid_gps(payload.get("lat"), payload.get("lng"))
    set_fields = {
        "last_seen": now,
        "flood": {
            "sequence": seq,
            "wl_mm": _as_num(payload.get("wl_mm")),
            "rain_mmph": _as_num(payload.get("rain_mmph")),
            "temp_c": _as_num(payload.get("temp_c")),
            "hum_pct": _as_num(payload.get("hum_pct")),
            "gps_fix": gps is not None,   # False = no fix; location is the last known one
            "at": now,
        },
    }
    if gps is not None:
        set_fields["location"] = {"lat": gps[0], "lng": gps[1], "at": now}
    advanced, _ = _advance_node(node_id, "flood.sequence", seq, set_fields, now,
                                reboot_gap_sec=90, seen_field="flood.at")
    return advanced


# blacklist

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