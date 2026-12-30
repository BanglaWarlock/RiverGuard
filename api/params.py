"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Query parameters shared by every history endpoint, and their parsing.

  ?from=<ISO time>   start of range (inclusive)
  ?to=<ISO time>     end of range (inclusive)
  ?last=<N><s|m|h|d|w>   shortcut for "the last N units" (e.g. last=6h), replaces ?from=
  ?limit=<n>         max rows (capped, see config)
  ?order=asc|desc    by timestamp, default newest first
  ?fields=a,b,c      only these fields (node_id and timestamp are always kept)
Times without a zone are read as UTC.
"""

import datetime
import re
from typing import Literal

from fastapi import HTTPException, Query

import config

_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_TOKEN = re.compile(r"(\d+)\s*([smhdw])")
_VALID_COMPOUND = re.compile(r"^(?:\d+\s*[smhdw]\s*)+$")


def utcnow():
    """ Naive UTC datetime, the same convention the parser stores. """
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def parse_time(value, name):
    """ ISO 8601 string -> naive UTC datetime, or HTTP 400. """
    # a '+' in a URL query string arrives as a space, so '+08:00' becomes ' 08:00'
    text = value.strip().replace(" ", "+")
    try:
        parsed = datetime.datetime.fromisoformat(text)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"'{name}' must be an ISO 8601 time, e.g. 2026-12-23T08:00:00Z",
        )
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return parsed


def parse_last(value):
    """ '90m', '6h', '1d12h', '2h 30m' -> timedelta, or HTTP 400. """
    text = value.strip().lower()
    if not _VALID_COMPOUND.match(text):
        raise HTTPException(
            status_code=400,
            detail="'last' must look like 30m, 6h, 7d30s, or 1d12h (units: s m h d w)",
        )
    total_seconds = sum(int(num) * _UNIT_SECONDS[unit] for num, unit in _TOKEN.findall(text))
    if total_seconds == 0:
        raise HTTPException(status_code=400, detail="'last' must be greater than 0")
    return datetime.timedelta(seconds=total_seconds)


def time_filter(from_=None, to=None, last=None):
    """ Mongo filter for the 'timestamp' field, or None when no range was asked for. """
    if last is not None and from_ is not None:
        raise HTTPException(status_code=400, detail="use either 'last' or 'from', not both")
    start = utcnow() - parse_last(last) if last is not None else None
    if from_ is not None:
        start = parse_time(from_, "from")
    end = parse_time(to, "to") if to is not None else None
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=400, detail="'from' must not be after 'to'")
    out = {}
    if start is not None:
        out["$gte"] = start
    if end is not None:
        out["$lte"] = end
    return out or None


def parse_bbox(value):
    """ 'minLng,minLat,maxLng,maxLat' (the GeoJSON order) -> Mongo filter on a node's location, or HTTP 400. """
    try:
        min_lng, min_lat, max_lng, max_lat = [float(x) for x in value.split(",")]
        if not (-180 <= min_lng <= max_lng <= 180 and -90 <= min_lat <= max_lat <= 90):
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=400,
                            detail="'bbox' must be minLng,minLat,maxLng,maxLat (e.g. 110.2,1.4,110.5,1.7)")
    return {"location.lng": {"$gte": min_lng, "$lte": max_lng},
            "location.lat": {"$gte": min_lat, "$lte": max_lat}}


class HistoryParams:
    """ FastAPI dependency: the shared history query parameters (see module docstring). """

    def __init__(
        self,
        from_: str | None = Query(None, alias="from", description="Start time, ISO 8601 (inclusive)"),
        to: str | None = Query(None, description="End time, ISO 8601 (inclusive)"),
        last: str | None = Query(None, description="Last N units, e.g. 30m, 6h, 7d"),
        limit: int | None = Query(None, ge=1, description="Maximum rows"),
        order: Literal["asc", "desc"] = Query("desc", description="Order by timestamp"),
        fields: str | None = Query(None, description="Comma separated fields to return"),
    ):
        self.from_ = from_
        self.to = to
        self.last = last
        self.limit = limit
        self.order = order
        self.fields = fields

    def row_limit(self):
        """ Rows to fetch: the requested limit, else the default, never above the cap. """
        return min(self.limit or config.DEFAULT_LIMIT, config.MAX_LIMIT)

    def series_limit(self):
        """ Rows for a downsampled series: a series is meant to be long, so it defaults to the cap. """
        return min(self.limit or config.MAX_LIMIT, config.MAX_LIMIT)

    def projection(self):
        """ Mongo projection. _id is never useful to a client. """
        projection = {"_id": 0}
        if self.fields:
            names = [f.strip() for f in self.fields.split(",") if f.strip()]
            if any(n.startswith("$") for n in names):
                raise HTTPException(status_code=400, detail="invalid field name in 'fields'")
            for name in names + ["node_id", "timestamp"]:
                projection[name] = 1
        return projection
