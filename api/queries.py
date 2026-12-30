"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Query helpers shared by the history routers (routes_history.py and routes_flood.py).
Plain functions, no endpoints here.
"""

from fastapi import HTTPException

import state
from params import time_filter


def db():
    return state.state["db"]


def require_node(node_id):
    """ 404 for a node that has never been seen (catches typos instead of returning an empty list). """
    if db().nodes.find_one({"node_id": node_id}, {"_id": 1}) is None:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found")


def node_filter(node_ids):
    """ Mongo condition for node_id from a list. """
    return node_ids[0] if len(node_ids) == 1 else {"$in": list(node_ids)}


def fetch_history(collection, p, node_ids=None, extra=None):
    """ Run one history query built from the shared parameters (params.HistoryParams).
    node_ids None = all nodes. Returns a list of documents. """
    query = dict(extra or {})
    if node_ids:
        query["node_id"] = node_filter(node_ids)
    window = time_filter(p.from_, p.to, p.last)
    if window:
        query["timestamp"] = window
    direction = 1 if p.order == "asc" else -1
    cursor = (collection.find(query, p.projection())
              .sort("timestamp", direction)
              .limit(p.row_limit()))
    return list(cursor)
