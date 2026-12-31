"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Database rows -> CSV files on disk (a temporary folder the caller deletes). One function per file; each returns
the number of data rows written. Values are the stored values: nothing is computed, lists and dictionaries that
have no column of their own are kept as JSON text.

Every time column comes twice: timestamp_utc (ISO 8601, ends in Z) and timestamp_local (REPORT_TIMEZONE).
"""
import csv
import datetime
import json

UTC = datetime.timezone.utc


def utc_text(ts):
    return ts.isoformat(timespec="milliseconds") + "Z" if ts else ""


def local_text(ts, tz):
    return ts.replace(tzinfo=UTC).astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if ts else ""


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        return json.dumps(value, separators=(",", ":"))
    if isinstance(value, datetime.datetime):
        return utc_text(value)
    return value


def _extra(doc, known):
    """JSON text of the fields a file has no column for, so a firmware that adds a field loses nothing."""
    rest = {k: v for k, v in doc.items() if k not in known}
    return json.dumps(rest, separators=(",", ":"), default=str) if rest else ""


def _write(path, header, rows):
    n = 0
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for row in rows:
            w.writerow([_cell(v) for v in row])
            n += 1
    return n


# ---- the history files ---------------------------------------------------------------------------

TELEMETRY_FIELDS = ["sequence", "uptime_minute", "sf", "tx_packets", "rx_packets", "tx_bytes", "rx_bytes"]
FLOOD_FIELDS = ["sequence", "wl_mm", "rain_mmph", "temp_c", "hum_pct", "lat", "lng"]
ROUTE_COLUMNS = [("d", "destination"), ("n", "next_hop"), ("h", "hops"), ("c", "cost"), ("l", "link_cost"),
                 ("ri", "rssi_dbm"), ("sn", "snr_db"), ("p", "path"), ("a", "age_ms"), ("q", "dest_sequence")]
ROUTE_KNOWN = {k for k, _ in ROUTE_COLUMNS}


def _time_cols(doc, tz):
    return [utc_text(doc.get("timestamp")), local_text(doc.get("timestamp"), tz), doc.get("node_id", "")]


def _fields_file(path, cursor, tz, fields):
    known = set(fields) | {"timestamp", "node_id"}
    header = ["timestamp_utc", "timestamp_local", "node_id"] + fields + ["extra"]
    return _write(path, header, ([*_time_cols(d, tz), *[d.get(f) for f in fields], _extra(d, known)] for d in cursor))


def telemetry(path, cursor, tz):
    return _fields_file(path, cursor, tz, TELEMETRY_FIELDS)


def flood_readings(path, cursor, tz):
    return _fields_file(path, cursor, tz, FLOOD_FIELDS)


def _route_rows(doc, tz, route_list, report_cols):
    """One row per route entry; a report with no entries still gets one (blank) row so it is not lost."""
    entries = [r for r in (route_list or []) if isinstance(r, dict)] or [{}]
    for r in entries:
        yield [*report_cols, *[r.get(k) for k, _ in ROUTE_COLUMNS], _extra(r, ROUTE_KNOWN)]


ROUTE_HEADER = [name for _, name in ROUTE_COLUMNS] + ["extra"]


def route_reports(path, cursor, tz):
    """Flattened: one row per route entry of each report (the stored report is a list inside one document)."""
    header = ["timestamp_utc", "timestamp_local", "node_id", "sequence", "uptime_ms"] + ROUTE_HEADER

    def rows():
        for d in cursor:
            cols = [*_time_cols(d, tz), d.get("s"), d.get("g")]
            yield from _route_rows(d, tz, d.get("r"), cols)
    n = _write(path, header, rows())
    return n


def route_changes(path, cursor, tz):
    header = ["timestamp_utc", "timestamp_local", "node_id", "sequence", "kind", "table_size",
              "added", "removed", "rerouted", "table"]
    return _write(path, header, (
        [*_time_cols(d, tz), d.get("s"), d.get("kind"), len(d.get("map") or []),
         d.get("added"), d.get("removed"), d.get("rerouted"), d.get("map")] for d in cursor))


def blacklists(path, cursor, tz):
    header = ["timestamp_utc", "timestamp_local", "network", "version", "sequence", "edge_count", "edges"]
    return _write(path, header, (
        [utc_text(d.get("timestamp")), local_text(d.get("timestamp"), tz), d.get("network"), d.get("v"),
         d.get("sequence"), len(d.get("edges") or []), d.get("edges")] for d in cursor))


# ---- the "latest" files (the nodes collection, one row per node) ----------------------------------

def nodes_latest(path, node_docs, tz):
    header = ["node_id", "last_seen_utc", "last_seen_local", "first_seen_utc", "sf", "uptime_minute",
              "tx_packets", "rx_packets", "tx_bytes", "rx_bytes", "link_count", "first_hop_rssi_dbm", "first_hop_snr_db",
              "wl_mm", "rain_mmph", "temp_c", "hum_pct", "flood_reading_utc", "gps_fix", "lat", "lng", "location_utc",
              "is_seeded"]

    def rows():
        for n in node_docs:
            fl, loc = n.get("flood") or {}, n.get("location") or {}
            yield [n.get("node_id"), utc_text(n.get("last_seen")), local_text(n.get("last_seen"), tz),
                   utc_text(n.get("first_seen")), n.get("sf"), n.get("uptime_minute"), n.get("tx_packets"),
                   n.get("rx_packets"), n.get("tx_bytes"), n.get("rx_bytes"), n.get("link_count"),
                   n.get("first_hop_rssi"), n.get("first_hop_snr"), fl.get("wl_mm"), fl.get("rain_mmph"),
                   fl.get("temp_c"), fl.get("hum_pct"), utc_text(fl.get("at")), fl.get("gps_fix"),
                   loc.get("lat"), loc.get("lng"), utc_text(loc.get("at")), n.get("is_seeded")]
    return _write(path, header, rows())


def routes_latest(path, node_docs, tz):
    """Each node's newest route report, flattened like route_reports.csv."""
    header = ["timestamp_utc", "timestamp_local", "node_id", "sequence", "uptime_ms"] + ROUTE_HEADER

    def rows():
        for n in node_docs:
            rl = n.get("routes_latest")
            if not isinstance(rl, dict):
                continue
            cols = [utc_text(rl.get("at")), local_text(rl.get("at"), tz), n.get("node_id"), rl.get("s"), rl.get("g")]
            yield from _route_rows(n, tz, rl.get("r"), cols)
    return _write(path, header, rows())

