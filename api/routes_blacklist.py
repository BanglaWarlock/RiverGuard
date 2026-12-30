"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Link blacklist policies. One policy per network; a network's CURRENT policy is its newest stored version
(newest by arrival time).

  GET /networks                        every network that ever published a policy
  GET /blacklists/current              the current policy of each network (?network= for one, ?at= for a past moment)
  GET /blacklists                      version history (?network=, from, to, last, limit, order)
  GET /blacklists/{network}/{sequence} one specific version (?v= when the same sequence was used by several v)
"""

from fastapi import APIRouter, Depends, HTTPException, Query

import state
from params import HistoryParams, parse_time, time_filter
from serializers import to_json

router = APIRouter(tags=["blacklists"])


def _db():
    return state.state["db"]


def current_policy(network, at=None):
    """ Newest stored policy of one network, or None. With 'at' (a naive UTC datetime): the policy that was
    current at that moment, i.e. the newest one stored at or before it. """
    query = {"network": network}
    if at is not None:
        query["timestamp"] = {"$lte": at}
    return _db().blacklists.find_one(query, {"_id": 0}, sort=[("timestamp", -1)])


@router.get("/networks")
def networks():
    """Every network that has published a policy, with its current version."""
    out = []
    for name in sorted(_db().blacklists.distinct("network")):
        doc = current_policy(name)
        out.append({
            "network": name,
            "v": doc.get("v"),
            "sequence": doc.get("sequence"),
            "edge_count": len(doc.get("edges") or []),
            "updated_at": doc.get("timestamp"),
            "versions": _db().blacklists.count_documents({"network": name}),
        })
    return to_json(out)


@router.get("/blacklists/current")
def blacklists_current(network: str | None = Query(None, description="Only this network"),
                       at: str | None = Query(None, description="The policy that was current at this time (ISO 8601)")):
    """The current policy of each network, as a list (one item per network).
    Empty 'edges' = nothing disabled. With ?at= : what was current at that moment."""
    when = parse_time(at, "at") if at is not None else None
    names = [network] if network else sorted(_db().blacklists.distinct("network"))
    docs = [d for d in (current_policy(n, when) for n in names) if d is not None]
    if network and not docs:
        raise HTTPException(status_code=404, detail=f"No policy stored for network '{network}'")
    return to_json(docs)


@router.get("/blacklists")
def blacklists(network: str | None = Query(None, description="Only this network"),
               p: HistoryParams = Depends()):
    """Policy version history, newest first by default. 'fields' is not used here."""
    query = {"network": network} if network else {}
    window = time_filter(p.from_, p.to, p.last)
    if window:
        query["timestamp"] = window
    direction = 1 if p.order == "asc" else -1
    docs = list(_db().blacklists.find(query, {"_id": 0}).sort("timestamp", direction).limit(p.row_limit()))
    return to_json(docs)


@router.get("/blacklists/{network}/{sequence}")
def blacklist_version(network: str, sequence: int, v: int | None = Query(None)):
    """One specific policy version of a network."""
    query = {"network": network, "sequence": sequence}
    if v is not None:
        query["v"] = v
    doc = _db().blacklists.find_one(query, {"_id": 0}, sort=[("timestamp", -1)])
    if doc is None:
        raise HTTPException(status_code=404,
                            detail=f"Blacklist sequence {sequence} not found for network '{network}'")
    return to_json(doc)
