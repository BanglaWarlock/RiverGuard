"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Radio (LoRa) history downsampled for charts, the counterpart of /flood/series.

  GET /radio/series                 one row per node per time bucket (?node_id=a&node_id=b&bucket=15m&last=24h)
  GET /nodes/{id}/radio/series      the same, for one node

Row fields:
  timestamp, node_id
  rssi_avg / rssi_min / rssi_max   signal strength of the node's DIRECT neighbours (routing entries where the
                                   destination is the next hop), dBm
  snr_avg / snr_min / snr_max      the same for signal-to-noise ratio, dB
  neighbours                   average number of direct neighbours per report
  packets                      telemetry messages in the bucket
  tx_per_min, rx_per_min       packets sent / received per minute (from the cumulative counters; a counter that
                               went down means the node restarted and is skipped)
  heard_ratio                  rx_per_min / tx_per_min: packets heard per packet sent
Fields with no data in a bucket are null.
"""

from fastapi import APIRouter, Depends, Query

from params import HistoryParams
from queries import db, require_node
from routes_flood import BUCKET_SECONDS, BucketName, _EPOCH, _match, _round
from serializers import to_json

router = APIRouter(tags=["radio"])

NODE_ID = Query(None, description="Repeat to ask for several nodes")


def _bucket_start(bucket_seconds):
    ms = bucket_seconds * 1000
    return {"$subtract": ["$timestamp", {"$mod": [{"$subtract": ["$timestamp", _EPOCH]}, ms]}]}


def signal_pipeline(match, bucket_seconds):
    """ route_reports -> one row per (node, bucket). Only direct neighbours count (entries with d == n).
    Each report is unwound into one row per neighbour; the row with index 0 marks a report, so
    neighbours per report = rows / reports. """
    return [
        {"$match": match},
        {"$project": {"node_id": 1, "t": _bucket_start(bucket_seconds),
                      "r": {"$filter": {"input": {"$ifNull": ["$r", []]}, "as": "e",
                                        "cond": {"$eq": ["$$e.d", "$$e.n"]}}}}},
        {"$unwind": {"path": "$r", "includeArrayIndex": "i"}},
        {"$group": {"_id": {"node_id": "$node_id", "t": "$t"},
                    "rssi_avg": {"$avg": "$r.ri"}, "rssi_min": {"$min": "$r.ri"}, "rssi_max": {"$max": "$r.ri"},
                    "snr_avg": {"$avg": "$r.sn"}, "snr_min": {"$min": "$r.sn"}, "snr_max": {"$max": "$r.sn"},
                    "rows": {"$sum": 1}, "reports": {"$sum": {"$cond": [{"$eq": ["$i", 0]}, 1, 0]}}}},
    ]


def traffic_pipeline(match, bucket_seconds):
    """ telemetry -> per (node, bucket): first/last counter values and times, sorted by time. """
    return [
        {"$match": match},
        {"$sort": {"timestamp": 1}},
        {"$group": {"_id": {"node_id": "$node_id", "t": _bucket_start(bucket_seconds)},
                    "packets": {"$sum": 1},
                    "first_ts": {"$first": "$timestamp"}, "last_ts": {"$last": "$timestamp"},
                    "first_tx": {"$first": "$tx_packets"}, "last_tx": {"$last": "$tx_packets"},
                    "first_rx": {"$first": "$rx_packets"}, "last_rx": {"$last": "$rx_packets"}}},
    ]


def _rate(newer, older, key):
    """ Packets per minute between two counter readings, or None (no data, or the node restarted). """
    minutes = (newer["last_ts"] - older["last_ts"]).total_seconds() / 60
    a, b = newer.get(f"last_{key}"), older.get(f"last_{key}")
    if minutes <= 0 or a is None or b is None or a < b:
        return None
    return (a - b) / minutes


def _traffic_rows(raw):
    """ Counters are cumulative, so a bucket's rate is the change since the previous bucket's last reading
    (or, for the first bucket, since its own first reading). """
    by_node = {}
    for doc in raw:
        by_node.setdefault(doc["_id"]["node_id"], []).append(doc)
    out = {}
    for node_id, docs in by_node.items():
        docs.sort(key=lambda d: d["_id"]["t"])
        prev = None
        for doc in docs:
            base = prev if prev is not None else {"last_ts": doc["first_ts"], "last_tx": doc["first_tx"], "last_rx": doc["first_rx"]}
            tx, rx = _rate(doc, base, "tx"), _rate(doc, base, "rx")
            out[(node_id, doc["_id"]["t"])] = {
                "packets": doc["packets"], "tx_per_min": tx, "rx_per_min": rx,
                "heard_ratio": (rx / tx) if tx and rx is not None else None}
            prev = doc
    return out


def _series(p, bucket, node_ids):
    seconds = BUCKET_SECONDS[bucket]
    match = _match(node_ids, p)
    signal = {(d["_id"]["node_id"], d["_id"]["t"]): d
              for d in db().route_reports.aggregate(signal_pipeline(match, seconds), allowDiskUse=True)}
    traffic = _traffic_rows(list(db().telemetry.aggregate(traffic_pipeline(match, seconds), allowDiskUse=True)))
    rows = []
    for key in sorted(set(signal) | set(traffic), key=lambda k: (k[1], k[0])):
        s, t = signal.get(key), traffic.get(key, {})
        rows.append({
            "timestamp": key[1], "node_id": key[0],
            "rssi_avg": _round(s["rssi_avg"]) if s else None, "rssi_min": s["rssi_min"] if s else None, "rssi_max": s["rssi_max"] if s else None,
            "snr_avg": _round(s["snr_avg"]) if s else None, "snr_min": s["snr_min"] if s else None, "snr_max": s["snr_max"] if s else None,
            "neighbours": _round(s["rows"] / s["reports"]) if s and s["reports"] else None,
            "packets": t.get("packets"),
            "tx_per_min": _round(t.get("tx_per_min")), "rx_per_min": _round(t.get("rx_per_min")),
            "heard_ratio": _round(t.get("heard_ratio")),
        })
    if p.order == "desc":
        rows.reverse()
    return to_json(rows[: p.series_limit()])


@router.get("/radio/series")
def radio_series(bucket: BucketName = Query(..., description="Bucket size. Aligned to UTC (1d = 00:00 UTC)"),
                 node_id: list[str] | None = NODE_ID,
                 p: HistoryParams = Depends()):
    """Radio signal (RSSI, SNR to direct neighbours) and packet rates per node per time bucket, for charts.
    Use this instead of /route-reports and /telemetry for long ranges. 'fields' is not used here."""
    return _series(p, bucket, node_id)


@router.get("/nodes/{node_id}/radio/series")
def node_radio_series(node_id: str,
                      bucket: BucketName = Query(..., description="Bucket size. Aligned to UTC (1d = 00:00 UTC)"),
                      p: HistoryParams = Depends()):
    """The same, for one node."""
    require_node(node_id)
    return _series(p, bucket, [node_id])
