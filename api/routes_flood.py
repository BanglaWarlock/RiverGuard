"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Everything about flood data.

  Now        GET /flood/latest                latest reading + location of every flood node (the map's data)
             GET /nodes/{id}/flood/latest     the same, for one node
  History    GET /flood/readings              every stored reading
             GET /nodes/{id}/flood
  Charts     GET /flood/series                downsampled: avg / min / max per time bucket (?bucket=1h)
             GET /nodes/{id}/flood/series
  Over time  GET /flood/summary               per node over a period: min / avg / max, when the peak was

History endpoints take the shared parameters from params.py (from, to, last, limit, order, fields).
The global ones also take node_id (repeatable).
"""

import datetime
import math
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from params import HistoryParams, parse_bbox, time_filter, utcnow
from queries import db, fetch_history, node_filter, require_node
from serializers import to_json

router = APIRouter(tags=["flood"])

NODE_ID = Query(None, description="Repeat to ask for several nodes")
FLOOD_FIELDS = ("wl_mm", "rain_mmph", "temp_c", "hum_pct")


# latest reading per node

def _number(value):
    """ A real, finite number or None (firmware JSON can carry NaN or text). """
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if ok else None


def _latest_row(node, now):
    """ One flat row from a node document that has flood data. """
    flood = node.get("flood") or {}
    location = node.get("location") or {}
    at = flood.get("at") if isinstance(flood.get("at"), datetime.datetime) else None
    age = round((now - at).total_seconds()) if at else None
    wl = _number(flood.get("wl_mm"))
    row = {
        "node_id": node["node_id"],
        "gps_fix": flood.get("gps_fix"),
        "lat": location.get("lat"),
        "lng": location.get("lng"),
        "wl_mm": wl,
        "rain_mmph": _number(flood.get("rain_mmph")),
        "temp_c": _number(flood.get("temp_c")),
        "hum_pct": _number(flood.get("hum_pct")),
        "at": at,
        "age_s": age,
    }
    return row


@router.get("/flood/latest")
def flood_latest(
    has_location: bool | None = Query(None, description="true = only nodes with a GPS location"),
    bbox: str | None = Query(None, description="Only nodes inside minLng,minLat,maxLng,maxLat"),
):
    """Latest flood reading and location of every node that has sent flood data, one flat row per node.
    'age_s' is how old the reading is."""
    now = utcnow()
    query = {"flood": {"$exists": True}}
    if has_location is not None:
        query["location"] = {"$exists": has_location}
    if bbox:
        query.update(parse_bbox(bbox))

    cursor = db().nodes.find(query, {"node_id": 1, "flood": 1, "location": 1, "_id": 0}).sort("node_id", 1)
    return to_json([_latest_row(n, now) for n in cursor])


@router.get("/nodes/{node_id}/flood/latest")
def node_flood_latest(node_id: str):
    """Latest flood reading of one node (same row as /flood/latest)."""
    node = db().nodes.find_one({"node_id": node_id}, {"node_id": 1, "flood": 1, "location": 1, "_id": 0})
    if node is None:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found")
    if not node.get("flood"):
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' has no flood data")
    return to_json(_latest_row(node, utcnow()))


# history

@router.get("/flood/readings")
def flood_readings(node_id: list[str] | None = NODE_ID,
                   p: HistoryParams = Depends()):
    """Flood sensor history (water level, rain, temperature, humidity, and the GPS the node sent)."""
    return to_json(fetch_history(db().flood_readings, p, node_id))


@router.get("/nodes/{node_id}/flood")
def node_flood(node_id: str, p: HistoryParams = Depends()):
    """Flood sensor history of one node."""
    require_node(node_id)
    return to_json(fetch_history(db().flood_readings, p, [node_id]))


# downsampled series (charts)

# bucket name -> seconds. Buckets are aligned to the Unix epoch, so in UTC: 1h starts on the hour,
# 1d starts at 00:00 UTC (08:00 in Malaysia).
BUCKET_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600,
                  "3h": 10800, "6h": 21600, "12h": 43200, "1d": 86400}
BucketName = Literal["1m", "5m", "15m", "30m", "1h", "3h", "6h", "12h", "1d"]
_EPOCH = datetime.datetime(1970, 1, 1)


def series_pipeline(match, bucket_seconds, direction, limit):
    """ Aggregation pipeline: one output row per (node, time bucket) with count, avg, min, max of each field.
    The bucket start is computed with plain arithmetic (timestamp minus its remainder), so it works on any
    MongoDB version. Missing and null values are ignored by $avg / $min / $max. """
    ms = bucket_seconds * 1000
    bucket_start = {"$subtract": ["$timestamp", {"$mod": [{"$subtract": ["$timestamp", _EPOCH]}, ms]}]}
    group = {"_id": {"node_id": "$node_id", "t": bucket_start}, "count": {"$sum": 1}}
    for field in FLOOD_FIELDS:
        group[f"{field}_avg"] = {"$avg": f"${field}"}
        group[f"{field}_min"] = {"$min": f"${field}"}
        group[f"{field}_max"] = {"$max": f"${field}"}
    return [
        {"$match": match},
        {"$group": group},
        {"$sort": {"_id.t": direction, "_id.node_id": 1}},
        {"$limit": limit},
    ]


def _round(value):
    return round(value, 2) if isinstance(value, float) else value


def _series_rows(raw):
    """ Aggregation output -> flat rows: timestamp (bucket start), node_id, count, <field>_avg/_min/_max. """
    rows = []
    for doc in raw:
        row = {k: _round(v) for k, v in doc.items() if k not in ("_id", "count")}
        rows.append({"timestamp": doc["_id"]["t"], "node_id": doc["_id"]["node_id"], "count": doc["count"],
                     **dict(sorted(row.items()))})
    return rows


def _match(node_ids, p):
    """ $match stage for flood_readings: nodes + time range from the shared parameters. """
    match = {}
    if node_ids:
        match["node_id"] = node_filter(node_ids)
    window = time_filter(p.from_, p.to, p.last)
    if window:
        match["timestamp"] = window
    return match


def _flood_series(p, bucket, node_ids):
    direction = 1 if p.order == "asc" else -1
    pipeline = series_pipeline(_match(node_ids, p), BUCKET_SECONDS[bucket], direction, p.series_limit())
    raw = list(db().flood_readings.aggregate(pipeline, allowDiskUse=True))
    return to_json(_series_rows(raw))


@router.get("/flood/series")
def flood_series(bucket: BucketName = Query(..., description="Bucket size. Aligned to UTC (1d = 00:00 UTC)"),
                 node_id: list[str] | None = NODE_ID,
                 p: HistoryParams = Depends()):
    """Flood readings downsampled for charts: one row per node per bucket with count and the average,
    minimum and maximum of water level (wl_mm), rain (rain_mmph), temperature and humidity.
    Use this instead of /flood/readings for long ranges. 'fields' is not used here."""
    return _flood_series(p, bucket, node_id)


@router.get("/nodes/{node_id}/flood/series")
def node_flood_series(node_id: str,
                      bucket: BucketName = Query(..., description="Bucket size. Aligned to UTC (1d = 00:00 UTC)"),
                      p: HistoryParams = Depends()):
    """The same, for one node."""
    require_node(node_id)
    return _flood_series(p, bucket, [node_id])


# summary over a period

def summary_pipeline(match):
    """ One row per node: count, first/last reading time, min / avg / max of each field, and when the
    water level peaked. Sorting by water level first makes $first the peak. """
    group = {"_id": "$node_id", "count": {"$sum": 1},
             "first_at": {"$min": "$timestamp"}, "last_at": {"$max": "$timestamp"},
             "wl_mm_peak_at": {"$first": "$timestamp"}}
    for field in FLOOD_FIELDS:
        group[f"{field}_avg"] = {"$avg": f"${field}"}
        group[f"{field}_min"] = {"$min": f"${field}"}
        group[f"{field}_max"] = {"$max": f"${field}"}
    return [{"$match": match}, {"$sort": {"wl_mm": -1}}, {"$group": group}, {"$sort": {"_id": 1}}]


@router.get("/flood/summary")
def flood_summary(node_id: list[str] | None = NODE_ID,
                  p: HistoryParams = Depends()):
    """What happened over a period (default: all time), one row per node: number of readings, first and
    last reading, min / avg / max of water level, rain, temperature and humidity, and when the water level
    peaked. Only from, to, last are used here."""
    raw = list(db().flood_readings.aggregate(summary_pipeline(_match(node_id, p)), allowDiskUse=True))
    rows = []
    for doc in raw:
        row = {k: _round(v) for k, v in doc.items() if k != "_id"}
        if row.get("wl_mm_max") is None:
            row["wl_mm_peak_at"] = None         # no water level in the period, so no peak
        rows.append({"node_id": doc["_id"], **row})
    return to_json(rows)
