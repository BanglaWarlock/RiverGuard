"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

The reporter's logic, with no process control: build and send the report for one day, work out which days are
pending, and run them. The database, the clock and the mail transport are passed in, so the tests drive all of it.
"""
import datetime
import shutil
import tempfile

import collect
import csv_export as ce
import mailer
import state_store
import summary
import windows
from log import log

FILES = ("telemetry", "flood_readings", "route_reports", "route_changes", "blacklists", "nodes_latest", "routes_latest")


def write_csvs(db, cfg, start, end, folder):
    """All CSV files for one window into `folder`. Returns ({name: path}, {name: data rows})."""
    tz = cfg.tz
    nodes = collect.nodes(db)          # one snapshot for both "latest" files
    jobs = {
        "telemetry": lambda p: ce.telemetry(p, collect.history(db, "telemetry", start, end), tz),
        "flood_readings": lambda p: ce.flood_readings(p, collect.history(db, "flood_readings", start, end), tz),
        "route_reports": lambda p: ce.route_reports(p, collect.history(db, "route_reports", start, end), tz),
        "route_changes": lambda p: ce.route_changes(p, collect.route_changes(db, start, end), tz),
        "blacklists": lambda p: ce.blacklists(p, collect.blacklists(db, start, end), tz),
        "nodes_latest": lambda p: ce.nodes_latest(p, nodes, tz),
        "routes_latest": lambda p: ce.routes_latest(p, nodes, tz),
    }
    paths, rows = {}, {}
    for name in FILES:
        path = f"{folder}/{name}.csv"
        rows[name] = jobs[name](path)
        paths[name] = path
    return paths, rows


def report_day(db, cfg, transport, day, now):
    """Build and send the report for one local day. Raises mailer.SendError if the mail server refuses.
    Returns the number of emails sent."""
    start, end = windows.day_bounds_utc(day, cfg.tz)
    folder = tempfile.mkdtemp(prefix="rg_report_")
    try:
        paths, rows = write_csvs(db, cfg, start, end, folder)
        body, total = summary.build(day, start, end, cfg, rows)
        subject = f"RiverGuard daily report {day.isoformat()}" + (" - NO DATA" if total == 0 else "")
        sent = mailer.send_report(cfg, transport, subject, body, [paths[n] for n in FILES], folder,
                                  label=f"riverguard_{day.isoformat()}")
        log(f"{day.isoformat()}: sent {sent} email(s); rows " + ", ".join(f"{n}={rows[n]}" for n in FILES[:5]))
        return sent
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def first_day(db, cfg, now):
    """Where to start when there is no state file: the local day of the oldest data from the last
    `max_backlog_days` days, or None when there is no data at all (then nothing is due yet)."""
    horizon = now - datetime.timedelta(days=cfg.max_backlog_days + 1)
    oldest = collect.earliest_data(db, horizon)
    return windows.local_date(oldest, cfg.tz) if oldest else None


def run_pending(db, cfg, transport, now):
    """Send every day that is due, oldest first. Stops at the first failure (state keeps the last good day).
    Returns (days_sent, error_text_or_None)."""
    newest = windows.newest_reportable_day(now, cfg.tz, cfg.report_time)
    last = state_store.read_last_day(cfg.state_dir)
    if last is None:
        start_day = first_day(db, cfg, now)
        if start_day is None or start_day > newest:
            return [], None
        last = start_day - datetime.timedelta(days=1)
        log(f"no state file; starting from {start_day} (the first day with data)")
    days, skipped = windows.pending_days(last, newest, cfg.max_backlog_days)
    if skipped:
        log(f"outage longer than {cfg.max_backlog_days} days: {skipped[0]} .. {skipped[1]} not emailed (still in the database)")
    sent = []
    for day in days:
        try:
            report_day(db, cfg, transport, day, now)
        except mailer.SendError as e:
            return sent, f"sending the report for {day} failed: {e}"
        state_store.write_last_day(cfg.state_dir, day)
        sent.append(day)
    return sent, None
