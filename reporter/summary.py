"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

The text of the email. The report is an EXPORT of the database to email, not an analysis, so the text is a short
receipt: which time range, how many rows are in each attached file. It does not grow with the number of nodes.
"""
from csv_export import local_text

HISTORY = ("telemetry", "flood_readings", "route_reports", "route_changes", "blacklists")
LATEST = ("nodes_latest", "routes_latest")


def build(day, start, end, cfg, file_rows):
    """Return (body_text, total_history_rows). `file_rows` is {csv name: data rows}."""
    tz = cfg.tz
    total = sum(file_rows[n] for n in HISTORY)
    lines = [f"RiverGuard daily report: {day.strftime('%A %d %B %Y')}", "",
             f"Time range : {local_text(start, tz)} to {local_text(end, tz)} ({cfg.timezone_name})",
             f"             {start:%Y-%m-%d %H:%M:%S} to {end:%Y-%m-%d %H:%M:%S} (UTC)", ""]
    if total == 0:
        lines += ["NO DATA was received in this time range. If the network was expected to be running, "
                  "check the gateway, the broker and the parser.", ""]
    lines.append("Rows exported (attached as one zip):")
    for name in HISTORY:
        lines.append(f"  {name + '.csv':<20} {file_rows[name]:>8}")
    lines.append("Each node's newest values at the time of this report:")
    for name in LATEST:
        lines.append(f"  {name + '.csv':<20} {file_rows[name]:>8}")
    return "\n".join(lines), total
