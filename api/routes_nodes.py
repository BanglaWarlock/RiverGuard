"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Live state, one document per node (the 'nodes' collection):

  GET /nodes                  every node, with filters
  GET /nodes/{node_id}        one node

Every node returned gets one computed field, last_seen_age_s: seconds since it was last heard from
(computed here so the reader does not depend on its own clock).
"""

import datetime

from fastapi import APIRouter, HTTPException, Query

import state
from params import parse_bbox, parse_last, utcnow
from serializers import to_json

router = APIRouter(tags=["nodes"])


def with_age(doc, now):
    """ Adds 'last_seen_age_s' to a node document. """
    last_seen = doc.get("last_seen")
    doc["last_seen_age_s"] = round((now - last_seen).total_seconds()) if isinstance(last_seen, datetime.datetime) else None
    return doc


@router.get("/nodes")
def list_nodes(
    has_flood: bool | None = Query(None, description="true = only nodes that sent flood data"),
    has_location: bool | None = Query(None, description="true = only nodes with a known GPS location"),
    bbox: str | None = Query(None, description="Only nodes inside minLng,minLat,maxLng,maxLat"),
    seen_within: str | None = Query(None, description="Only nodes heard from in the last N units, e.g. 15m"),
    silent_for: str | None = Query(None, description="Only nodes NOT heard from for the last N units, e.g. 15m"),
    fields: str | None = Query(None, description="Comma separated fields to return (node_id is always kept)"),
):
    """All nodes with their latest state, sorted by node_id. Filters combine (AND)."""
    now = utcnow()

    query = {}
    last_seen = {}
    if seen_within:
        last_seen["$gte"] = now - parse_last(seen_within)
    if silent_for:
        last_seen["$lt"] = now - parse_last(silent_for)
    if last_seen:
        query["last_seen"] = last_seen
        if "$gte" not in last_seen:       # silent_for alone also covers nodes that were never seen
            query = {"$or": [{"last_seen": last_seen}, {"last_seen": None}]}
    if has_flood is not None:
        query["flood"] = {"$exists": has_flood}
    if has_location is not None:
        query["location"] = {"$exists": has_location}
    if bbox:
        query.update(parse_bbox(bbox))

    projection = {"_id": 0}
    if fields:
        names = [f.strip() for f in fields.split(",") if f.strip()]
        if any(n.startswith("$") for n in names):
            raise HTTPException(status_code=400, detail="invalid field name in 'fields'")
        for name in names + ["node_id", "last_seen"]:
            projection[name] = 1

    docs = state.state["db"].nodes.find(query, projection).sort("node_id", 1)
    return [to_json(with_age(doc, now)) for doc in docs]


@router.get("/nodes/{node_id}")
def get_node(node_id: str):
    """One node's latest state, including its latest routing table (routes_latest)."""
    doc = state.state["db"].nodes.find_one({"node_id": node_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found")
    return to_json(with_age(doc, utcnow()))
