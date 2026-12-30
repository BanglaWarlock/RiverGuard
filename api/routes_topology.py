"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

The mesh as a graph, ready to draw.

  GET /topology                 the network now (from every node's latest routing table)
  GET /topology?at=<ISO time>   the network as it was at that moment (rebuilt from route_changes)

Response:
  nodes       one per node: id, location (if known), seconds since last heard. Endpoints of a link that never reported
              themselves appear as stubs with known=false, so no link points at a missing node.
  links       directed: 'from' reported 'to' as its next hop. Direct neighbours only (one radio hop).
              ri / sn are the firmware's raw signal values for that link (live mode only, null in ?at= mode).
              routes_via = how many destinations 'from' reaches through 'to'.
  blacklists  the current (or ?at=) policy of each network: edges the mesh must not use.

A routing table entry is {d: destination, n: next hop, h: hops, p: path, ri, sn}.
The link from a node to its next hop 'n' exists whatever the destination 'd' is.
"""

from fastapi import APIRouter, Query

import state
from params import parse_time, utcnow
from routes_blacklist import current_policy
from routes_nodes import with_age
from serializers import to_json

router = APIRouter(tags=["topology"])

_NODE_FIELDS = {"_id": 0, "node_id": 1, "last_seen": 1, "location": 1}


def links_from_table(reporter, entries):
    """ Routing table entries -> {(from, to): link}. A link is created for every next hop; the signal
    values come from the entry where the next hop IS the destination (a direct neighbour). """
    links = {}
    for entry in entries or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("n"), str):
            continue
        key = (reporter, entry["n"])
        link = links.setdefault(key, {"from": reporter, "to": entry["n"], "ri": None, "sn": None, "routes_via": 0})
        link["routes_via"] += 1
        if entry.get("d") == entry["n"]:
            link["ri"] = entry.get("ri")
            link["sn"] = entry.get("sn")
    return links


def _node_row(doc, table_at, now, live):
    location = doc.get("location") or {}
    row = {
        "node_id": doc["node_id"],
        "known": True,
        "lat": location.get("lat"),
        "lng": location.get("lng"),
        "table_at": table_at,       # when the routing table used here was received
    }
    if live:
        row["last_seen_age_s"] = with_age(dict(doc), now)["last_seen_age_s"]
    return row


def _live(db, now):
    tables = {}
    docs = list(db.nodes.find({}, {**_NODE_FIELDS, "routes_latest.r": 1, "routes_latest.at": 1}))
    for doc in docs:
        latest = doc.get("routes_latest") or {}
        tables[doc["node_id"]] = (latest.get("r"), latest.get("at"))
    return docs, tables


def _as_of(db, at):
    """ Latest routing table of every node at or before 'at', from the change log. """
    pipeline = [
        {"$match": {"timestamp": {"$lte": at}}},
        {"$sort": {"timestamp": -1}},
        {"$group": {"_id": "$node_id", "doc": {"$first": "$$ROOT"}}},
    ]
    tables = {}
    for row in db.route_changes.aggregate(pipeline, allowDiskUse=True):
        tables[row["_id"]] = (row["doc"].get("map"), row["doc"].get("timestamp"))
    docs = list(db.nodes.find({"node_id": {"$in": list(tables)}}, _NODE_FIELDS)) if tables else []
    return docs, tables


@router.get("/topology")
def topology(at: str | None = Query(None, description="The network as it was at this time (ISO 8601). Omit for now.")):
    """The mesh as nodes + links (+ the blacklist policies), the data a network graph needs."""
    db = state.state["db"]
    now = utcnow()
    when = parse_time(at, "at") if at is not None else None
    live = when is None
    docs, tables = _live(db, now) if live else _as_of(db, when)
    stored = {d["node_id"]: d for d in docs}

    links = {}
    for reporter, (entries, _) in tables.items():
        links.update(links_from_table(reporter, entries))

    # a link end that has no routing table of its own (a pure neighbour) may still be a node we know
    ends = {end for link in links.values() for end in (link["from"], link["to"])}
    missing = sorted(ends - set(stored))
    if missing:
        stored.update({d["node_id"]: d for d in db.nodes.find({"node_id": {"$in": missing}}, _NODE_FIELDS)})

    nodes = [_node_row(stored[nid], tables.get(nid, (None, None))[1], now, live) for nid in sorted(stored)]
    for key in sorted(ends - set(stored)):
        nodes.append({"node_id": key, "known": False, "lat": None, "lng": None, "table_at": None})

    policies = [p for p in (current_policy(n, when) for n in sorted(db.blacklists.distinct("network"))) if p]
    return to_json({
        "mode": "live" if live else "at",
        "at": now if live else when,
        "nodes": nodes,
        "links": [links[k] for k in sorted(links)],
        "blacklists": [{"network": p["network"], "sequence": p.get("sequence"), "edges": p.get("edges") or []}
                       for p in policies],
    })
