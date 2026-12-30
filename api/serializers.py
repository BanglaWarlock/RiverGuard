"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Turns MongoDB documents into JSON-safe values.

All timestamps in the database are naive UTC datetimes. They leave the API as
ISO 8601 strings that END WITH 'Z' (e.g. 2026-12-23T14:05:00.000Z). Without the
'Z', browsers read the time as LOCAL time and every chart is shifted.
"""

import datetime
import math

from bson import ObjectId


def to_json(value):
    """Recursively convert a Mongo value to something JSON can carry.
    datetime -> 'YYYY-MM-DDTHH:MM:SS.mmmZ', ObjectId -> str,
    NaN / Infinity -> None (JSON cannot represent them)."""
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            value = value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return value.isoformat(timespec="milliseconds") + "Z"
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json(v) for v in value]
    return value
