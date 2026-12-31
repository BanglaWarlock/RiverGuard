"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Which days are reported, and when. Pure functions, no database, no clock of their own: easy to test.

A report covers ONE local calendar day (00:00 to 24:00 in REPORT_TIMEZONE). It is sent on the next day at
REPORT_TIME. The database stores naive UTC, so each day is converted to a UTC range for the queries.
"""
import datetime

UTC = datetime.timezone.utc


def to_utc_naive(aware):
    return aware.astimezone(UTC).replace(tzinfo=None)


def day_bounds_utc(day, tz):
    """(start, end) of a local calendar day as naive UTC datetimes; end is exclusive."""
    start = datetime.datetime.combine(day, datetime.time.min, tzinfo=tz)
    end = datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time.min, tzinfo=tz)
    return to_utc_naive(start), to_utc_naive(end)


def local_date(utc_naive, tz):
    return utc_naive.replace(tzinfo=UTC).astimezone(tz).date()


def newest_reportable_day(now_utc, tz, report_time):
    """The latest local day whose report is due at `now_utc`: yesterday once REPORT_TIME has passed
    today, otherwise the day before yesterday."""
    now_local = now_utc.replace(tzinfo=UTC).astimezone(tz)
    day = now_local.date() - datetime.timedelta(days=1)
    if now_local.time() < report_time:
        day -= datetime.timedelta(days=1)
    return day


def pending_days(last_day, newest_day, max_backlog):
    """Days still to send, oldest first, and the (first, last) range that was skipped because the
    backlog was longer than `max_backlog` (or None). Only the most recent days are sent after a long
    outage; the older data is still in the database."""
    if last_day is None or last_day >= newest_day:
        return [], None
    days = []
    cursor = last_day + datetime.timedelta(days=1)
    while cursor <= newest_day:
        days.append(cursor)
        cursor += datetime.timedelta(days=1)
    if len(days) <= max_backlog:
        return days, None
    skipped = (days[0], days[-max_backlog - 1])
    return days[-max_backlog:], skipped


def next_run_utc(now_utc, tz, report_time):
    """The next moment REPORT_TIME occurs (naive UTC), strictly after `now_utc`."""
    now_local = now_utc.replace(tzinfo=UTC).astimezone(tz)
    candidate = datetime.datetime.combine(now_local.date(), report_time, tzinfo=tz)
    if candidate <= now_local:
        candidate = datetime.datetime.combine(now_local.date() + datetime.timedelta(days=1), report_time, tzinfo=tz)
    return to_utc_naive(candidate)
