"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

RiverGuard reporter: a long-running container that emails one daily report per local day.

    python reporter.py                 run forever: wake at REPORT_TIME, send what is due (catches up after downtime)
    python reporter.py --once          send whatever is due now, then exit (exit code 0 ok, 2 failed)
    python reporter.py --day 2026-10-13   re-send one day; does not touch the state file
    python reporter.py --check         check the settings and the database connection, send nothing

The loop never exits on a database or mail problem (a crash loop would hammer the server). It logs, retries
after RETRY_MINUTES, and sends at most one "reporter problem" email per local day.
"""
import argparse
import datetime
import sys
import time

import pymongo

import config as config_mod
import mailer
import service
import windows
from log import log


def connect(cfg):
    client = pymongo.MongoClient(cfg.db_uri, serverSelectionTimeoutMS=8000)
    client.admin.command("ping")
    return client, client[cfg.db_name]


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def alert_once_a_day(cfg, transport, problem, alerted):
    """Email a short problem notice, at most once per local day. Returns the updated `alerted` day."""
    today = windows.local_date(utcnow(), cfg.tz)
    if alerted == today or not cfg.email_ready:
        return alerted
    try:
        mailer.send_text(cfg, transport, "RiverGuard reporter problem",
                         f"The daily report could not be completed.\n\n{problem}\n\n"
                         f"The reporter will keep retrying every {cfg.retry_minutes} minutes and will send the "
                         f"missed days (up to {cfg.max_backlog_days}) as soon as it works again.")
        return today
    except mailer.SendError as e:
        log(f"could not send the problem notice either: {e}")
        return alerted


def sleep_until(target_utc, stop_check=lambda: False):
    """Sleep in short chunks (so a clock change or a container stop is noticed quickly)."""
    while True:
        remaining = (target_utc - utcnow()).total_seconds()
        if remaining <= 0 or stop_check():
            return
        time.sleep(min(30, remaining))


def daemon(cfg, transport):
    log(f"started: report at {cfg.report_time.strftime('%H:%M')} {cfg.timezone_name}, "
        f"catch-up up to {cfg.max_backlog_days} days, recipients: {len(cfg.recipients)}")
    alerted = None
    client = db = None
    while True:
        problem = None
        try:
            if db is None:
                client, db = connect(cfg)
            sent, problem = service.run_pending(db, cfg, transport, utcnow())
            if sent:
                log(f"done: {len(sent)} day(s) reported ({sent[0]} .. {sent[-1]})")
        except pymongo.errors.PyMongoError as e:
            problem = f"the database is not reachable or failed: {type(e).__name__}"
            db = None
        if problem:
            log(problem)
            alerted = alert_once_a_day(cfg, transport, problem, alerted)
            sleep_until(utcnow() + datetime.timedelta(minutes=cfg.retry_minutes))
        else:
            nxt = windows.next_run_utc(utcnow(), cfg.tz, cfg.report_time)
            log(f"idle; next report at {nxt.replace(tzinfo=windows.UTC).astimezone(cfg.tz):%Y-%m-%d %H:%M} {cfg.timezone_name}")
            sleep_until(nxt)


def main(argv=None):
    ap = argparse.ArgumentParser(description="RiverGuard daily email reporter")
    ap.add_argument("--once", action="store_true", help="send what is due now and exit")
    ap.add_argument("--day", help="re-send one local day (YYYY-MM-DD); state file is not changed")
    ap.add_argument("--check", action="store_true", help="check settings and database only")
    args = ap.parse_args(argv)

    try:
        cfg = config_mod.load()
    except config_mod.ConfigError as e:
        log(f"settings error: {e}")
        return 1
    transport = mailer.Transport(cfg)

    if args.check:
        try:
            _, db = connect(cfg)
            log(f"database ok ({db.name}); email {'configured' if cfg.email_ready else 'NOT configured (needs SMTP_USER, SMTP_PASS, RECIPIENTS)'}")
            return 0 if cfg.email_ready else 1
        except pymongo.errors.PyMongoError as e:
            log(f"database not reachable: {type(e).__name__}")
            return 1

    if (args.once or args.day) and not cfg.email_ready:
        log("email is not configured (needs SMTP_USER, SMTP_PASS and RECIPIENTS)")
        return 1

    if args.day:
        try:
            day = datetime.date.fromisoformat(args.day)
            _, db = connect(cfg)
            service.report_day(db, cfg, transport, day, utcnow())
            return 0
        except ValueError:
            log("--day must look like 2026-10-13")
        except (pymongo.errors.PyMongoError, mailer.SendError) as e:
            log(f"failed: {type(e).__name__}: {e}")
        return 2

    if args.once:
        try:
            _, db = connect(cfg)
            sent, problem = service.run_pending(db, cfg, transport, utcnow())
        except pymongo.errors.PyMongoError as e:
            log(f"the database is not reachable or failed: {type(e).__name__}")
            return 2
        log(f"{len(sent)} day(s) sent" + (f"; {problem}" if problem else ""))
        return 2 if problem else 0

    if not cfg.email_ready:
        log("WARNING: email is not configured (needs SMTP_USER, SMTP_PASS and RECIPIENTS); reports cannot be sent")
    try:
        daemon(cfg, transport)
    except KeyboardInterrupt:
        log("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
