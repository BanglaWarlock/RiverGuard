"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Network history endpoints (append-only collections the parser fills).
Every one takes the same query parameters (see params.py): from, to, last, limit, order, fields.
The global ones also take node_id (repeatable).

  GET /telemetry                 telemetry, any node(s)       (?node_id=a&node_id=b)
  GET /nodes/{id}/telemetry      the same, for one node
  GET /route-reports             raw routing tables
  GET /nodes/{id}/route-reports
  GET /route-changes             topology changes only (?kind=baseline|change)
  GET /nodes/{id}/route-changes

Flood history lives in routes_flood.py.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query

from params import HistoryParams
from queries import db, fetch_history, require_node
from serializers import to_json

router = APIRouter(tags=["history"])

NODE_ID = Query(None, description="Repeat to ask for several nodes")
KIND = Query(None, description="baseline = first report seen for a node, change = topology changed")


@router.get("/telemetry")
def telemetry(node_id: list[str] | None = NODE_ID, p: HistoryParams = Depends()):
    """Telemetry history: radio counters per node. Counters are cumulative, so the difference between
    two rows gives the rate (packet loss etc.), computed by the reader."""
    return to_json(fetch_history(db().telemetry, p, node_id))


@router.get("/nodes/{node_id}/telemetry")
def node_telemetry(node_id: str, p: HistoryParams = Depends()):
    """Telemetry history of one node."""
    require_node(node_id)
    return to_json(fetch_history(db().telemetry, p, [node_id]))


@router.get("/route-reports")
def route_reports(node_id: list[str] | None = NODE_ID,
                  p: HistoryParams = Depends()):
    """Raw route reports: each row is one node's complete routing table at one moment.
    Large. For 'what changed', use /route-changes instead."""
    return to_json(fetch_history(db().route_reports, p, node_id))


@router.get("/nodes/{node_id}/route-reports")
def node_route_reports(node_id: str, p: HistoryParams = Depends()):
    """Raw route reports of one node."""
    require_node(node_id)
    return to_json(fetch_history(db().route_reports, p, [node_id]))


@router.get("/route-changes")
def route_changes(node_id: list[str] | None = NODE_ID,
                  kind: Literal["baseline", "change"] | None = KIND, p: HistoryParams = Depends()):
    """When the network topology changed: destinations added, removed or rerouted, with the full
    table after the change."""
    extra = {"kind": kind} if kind else None
    return to_json(fetch_history(db().route_changes, p, node_id, extra))


@router.get("/nodes/{node_id}/route-changes")
def node_route_changes(node_id: str, kind: Literal["baseline", "change"] | None = KIND,
                       p: HistoryParams = Depends()):
    """Topology changes seen by one node."""
    require_node(node_id)
    extra = {"kind": kind} if kind else None
    return to_json(fetch_history(db().route_changes, p, [node_id], extra))
